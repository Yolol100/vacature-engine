package mcpapp

import (
	"context"
	"errors"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func webactueelConnect(t *testing.T, r webactueelReader, days int) *mcp.ClientSession {
	t.Helper()
	ctx := context.Background()
	clientTransport, serverTransport := mcp.NewInMemoryTransports()
	server, err := newWebactueelReadOnlyServer(r, days).Connect(ctx, serverTransport, nil)
	if err != nil { t.Fatal(err) }
	t.Cleanup(func(){ _ = server.Close() })
	client, err := mcp.NewClient(&mcp.Implementation{Name:"readonly-qa", Version:"1"}, nil).Connect(ctx, clientTransport, nil)
	if err != nil { t.Fatal(err) }
	t.Cleanup(func(){ _ = client.Close() })
	return client
}

func TestWebactueelExactReadOnlyCatalogue(t *testing.T) {
	r := readerThatFinds(t)
	originalSearch := r.searchJobs
	calls := 0
	r.searchJobs = func(ctx context.Context, in SearchInput) (SearchJobsResult, error) {
		calls++
		v := in.QueryValues()
		if v.Get("q") != "WordPress" || v.Get("countries") != "NL" || v.Get("regions") != "eu,global" || v.Get("work_mode") != "remote" || v.Get("posted_within_days") != "7" || v.Has("salary_min") {
			t.Errorf("unexpected discovery scope: %v", v)
		}
		limit, offset := in.Page()
		if limit != 20 || offset != 0 { t.Errorf("unexpected page %d/%d", limit, offset) }
		return originalSearch(ctx,in)
	}
	s := webactueelConnect(t,r,7)
	ctx := context.Background()
	list, err := s.ListTools(ctx,nil)
	if err != nil { t.Fatal(err) }
	want := map[string]map[string]any{
		"search_jobs":{"term":"WordPress","limit":20,"offset":0},
		"get_job":{"slug":"wp-fixture-1"},
		"check_jobs_open":{"slugs":[]string{"wp-fixture-1"}},
	}
	if len(list.Tools)!=len(want) { t.Fatalf("unexpected catalogue count: %d",len(list.Tools)) }
	for _, tool := range list.Tools {
		args, ok := want[tool.Name]
		if !ok { t.Fatalf("unexpected tool %s",tool.Name) }
		if tool.Annotations==nil || !tool.Annotations.ReadOnlyHint || tool.OutputSchema==nil { t.Fatalf("unsafe tool descriptor: %s",tool.Name) }
		res, err := s.CallTool(ctx,&mcp.CallToolParams{Name:tool.Name,Arguments:args})
		if err!=nil || res==nil || res.IsError { t.Fatalf("%s failed: %v",tool.Name,err) }
		raw, err := json.Marshal(res.StructuredContent)
		if err != nil { t.Fatal(err) }
		var data struct {
			VerificationStatus string `json:"verification_status"`
			VerifiedCount *int `json:"verified_count"`
			FinalScoreAuthorized *bool `json:"final_score_authorized"`
		}
		if err := json.Unmarshal(raw,&data); err != nil { t.Fatal(err) }
		if data.VerificationStatus!="discovery_only" || data.FinalScoreAuthorized==nil || *data.FinalScoreAuthorized || data.VerifiedCount==nil || *data.VerifiedCount!=0 {
			t.Fatalf("incorrect verification gate: %s",raw)
		}
	}
	if calls!=1 { t.Fatalf("unexpected search calls: %d",calls) }
	denied := []string{"save_job","apply","auto_apply","send_mail","update_profile","report_problem","tool_search"}
	for _, name := range denied {
		res, err := s.CallTool(ctx,&mcp.CallToolParams{Name:name,Arguments:map[string]any{}})
		if err==nil && res!=nil && !res.IsError { t.Fatalf("unlisted action executed: %s",name) }
	}
}

func TestWebactueelRejectInvalidInputsBeforeReader(t *testing.T) {
	r := fakeReader{
		searchJobs: func(context.Context,SearchInput)(SearchJobsResult,error){ t.Fatal("invalid search reached reader"); return SearchJobsResult{},nil },
		jobDetail: func(context.Context,string)(JobResult,error){ t.Fatal("invalid detail reached reader"); return JobResult{},nil },
		checkJobsOpen: func(context.Context,[]string)([]JobOpenState,error){ t.Fatal("invalid liveness reached reader"); return nil,nil },
	}
	s := webactueelConnect(t,r,7)
	cases := []struct{name string; args map[string]any}{
		{"search_jobs",map[string]any{"term":"Shopify","limit":20,"offset":0}},
		{"search_jobs",map[string]any{"term":"WordPress","limit":51,"offset":0}},
		{"search_jobs",map[string]any{"term":"WordPress","limit":1,"offset":10000}},
		{"search_jobs",map[string]any{"term":"WordPress","limit":20,"offset":-1}},
		{"get_job",map[string]any{"slug":"../../private"}},
		{"check_jobs_open",map[string]any{"slugs":[]string{"a","a"}}},
		{"check_jobs_open",map[string]any{"slugs":[]string{}}},
	}
	for _, c := range cases {
		res, err := s.CallTool(context.Background(),&mcp.CallToolParams{Name:c.name,Arguments:c.args})
		if err==nil && res!=nil && !res.IsError { t.Fatalf("invalid arguments accepted: %s %v",c.name,c.args) }
	}
}

func TestWebactueelHTTPFailClosedAndInitialize(t *testing.T) {
	reader := readerThatFinds(t)
	allow := func(*http.Request)bool{return true}
	deny := func(*http.Request)bool{return false}
	valid := func(*http.Request)(int,error){return 7,nil}
	invalid := func(*http.Request)(int,error){return 90,nil}
	unavailable := func(*http.Request)(int,error){return 0,errors.New("private config unavailable")}
	body := `{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"qa","version":"1"}}}`
	for _, c := range []struct{name string; auth func(*http.Request)bool; policy func(*http.Request)(int,error); want int}{
		{"no owner check",nil,valid,401},{"owner rejected",deny,valid,401},
		{"missing policy",allow,nil,503},{"invalid policy",allow,invalid,503},
		{"unavailable policy",allow,unavailable,503},{"authorized initialize",allow,valid,200},
	}{
		t.Run(c.name,func(t *testing.T){
			req:=httptest.NewRequest(http.MethodPost,"/mcp",strings.NewReader(body))
			req.Header.Set("Content-Type","application/json")
			req.Header.Set("Accept","application/json, text/event-stream")
			// A spoofed identity header must not change the callback's decision.
			req.Header.Set(AccountUserIDHeader,"42")
			rec:=httptest.NewRecorder()
			WebactueelReadOnlyHandler(reader,c.auth,c.policy).ServeHTTP(rec,req)
			if rec.Code!=c.want { t.Fatalf("status %d, want %d: %s",rec.Code,c.want,rec.Body.String()) }
			if c.want==200 && !strings.Contains(rec.Body.String(),"webactueel-freehire-readonly") { t.Fatal("initialize did not return candidate identity") }
		})
	}
}
