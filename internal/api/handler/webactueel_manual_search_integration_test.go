//go:build integration

package handler

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
	"time"

	"github.com/strelov1/freehire/internal/platform/db"
	"github.com/strelov1/freehire/internal/search/search"
	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/wait"
)

// Synthetic rows only. The real PostgreSQL read model, native index and native
// HTTP handler feed the actual Python adapter. No live provider or application
// request is made; this test never considers a provider hint verified.
func TestWebactueelManualSearchChain(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 4*time.Minute)
	defer cancel()
	pool := startPostgres(t)
	const key = "synthetic-test-search-key"
	meili, err := testcontainers.GenericContainer(ctx, testcontainers.GenericContainerRequest{
		ContainerRequest: testcontainers.ContainerRequest{
			Image: "getmeili/meilisearch:v1.49.0",
			ExposedPorts: []string{"7700/tcp"},
			Env: map[string]string{"MEILI_MASTER_KEY": key, "MEILI_ENV": "development", "MEILI_NO_ANALYTICS": "true"},
			WaitingFor: wait.ForHTTP("/health").WithPort("7700/tcp").WithStartupTimeout(time.Minute),
		},
		Started: true,
	})
	if err != nil { t.Fatal(err) }
	t.Cleanup(func() { _ = meili.Terminate(context.Background()) })
	host, err := meili.Host(ctx)
	if err != nil { t.Fatal(err) }
	port, err := meili.MappedPort(ctx, "7700/tcp")
	if err != nil { t.Fatal(err) }
	client := search.NewClient("http://"+host+":"+port.Port(), key)
	if err := client.EnsureIndex(ctx); err != nil { t.Fatal(err) }

	now := time.Now().UTC()
	cases := []struct{ slug, country, region, mode string; age int }{
		{"wa-fixture-nl", "NL", "eu", "remote", 1},
		{"wa-fixture-hybrid", "NL", "eu", "hybrid", 1},
		{"wa-fixture-us", "US", "north_america", "remote", 1},
		{"wa-fixture-old", "NL", "eu", "remote", 60},
	}
	docs := make([]search.JobDocument, 0, len(cases))
	for _, f := range cases {
		var id int64
		when := now.AddDate(0, 0, -f.age)
		err := pool.QueryRow(ctx,
			"INSERT INTO jobs (source,external_id,public_slug,url,title,company,company_slug,location,description,posted_at,created_at,countries,regions,work_mode,category,seniority,posting_language,employment_type,enrichment) VALUES ('greenhouse',$1,$1,$2,'WordPress Developer','Synthetic Test Employer','wa-fixture',$3,$4,$5,$5,ARRAY[$6]::text[],ARRAY[$7]::text[],$8,'frontend','middle','en','full_time',$9::jsonb) RETURNING id",
			f.slug, "https://example.org/jobs/"+f.slug, f.country,
			"Synthetic fixture only: develop WordPress, WooCommerce, Elementor, Gutenberg and ACF websites, themes and plugins. Guaranteed EUR 48000 annual base salary.",
			when, f.country, f.region, f.mode,
			"{\"salary_min\":48000,\"salary_max\":60000,\"salary_currency\":\"EUR\",\"salary_period\":\"year\"}",
		).Scan(&id)
		if err != nil { t.Fatalf("seed %s: %v", f.slug, err) }
		row, err := db.New(pool).GetJob(ctx, id)
		if err != nil { t.Fatalf("read %s: %v", f.slug, err) }
		doc, err := search.FromJob(row, "ats")
		if err != nil { t.Fatalf("index %s: %v", f.slug, err) }
		docs = append(docs, doc)
	}
	if err := client.IndexJobs(ctx, docs); err != nil { t.Fatal(err) }

	root, err := filepath.Abs("../../../webactueel/controller/src")
	if err != nil { t.Fatal(err) }
	runPython := func(code string, in []byte) []byte {
		t.Helper()
		cmd := exec.CommandContext(ctx, "python3", "-B", "-c", code)
		cmd.Env = []string{"PATH="+os.Getenv("PATH"), "PYTHONPATH="+root, "PYTHONDONTWRITEBYTECODE=1"}
		cmd.Stdin = bytes.NewReader(in)
		var stderr bytes.Buffer
		cmd.Stderr = &stderr
		out, err := cmd.Output()
		if err != nil { t.Fatalf("controller: %v: %s", err, stderr.String()) }
		return out
	}
	config := json.RawMessage("{\"policy_version\":\"synthetic-high-income\",\"vacancy_allowed_employer_regions\":\"world_bank_high_income\",\"vacancy_income_classification_id\":\"world_bank_fy2027\",\"allowed_work_locations\":\"NL\",\"vacancy_require_verified_salary_for_final\":\"TRUE\",\"vacancy_browser_fallback_if_under_target\":\"TRUE\",\"target_role_families\":\"wordpress_ecosystem\",\"max_posting_age_days\":\"14\",\"min_monthly_salary_eur\":\"3000\"}")
	plan := runPython("import sys,json; from freehire_bridge import search_plan; print(json.dumps(search_plan(json.load(sys.stdin))))", config)
	var p struct { Queries []struct { RelativeURL string `json:"relative_url"`; Params map[string]any } }
	if err := json.Unmarshal(plan, &p); err != nil { t.Fatal(err) }
	if len(p.Queries) != 6 { t.Fatalf("queries: %d", len(p.Queries)) }
	app := searchApp(client)
	pages := make([]map[string]any, 0, len(p.Queries))
	for _, query := range p.Queries {
		status, body := rawGet(t, app, query.RelativeURL)
		if status != 200 { t.Fatalf("native HTTP status %d: %s", status, body) }
		var response map[string]any
		if err := json.Unmarshal([]byte(body), &response); err != nil { t.Fatal(err) }
		pages = append(pages, map[string]any{"query": query.Params["q"], "response": response})
	}
	payload, err := json.Marshal(map[string]any{"config": config, "pages": pages})
	if err != nil { t.Fatal(err) }
	out := runPython(
		"import sys,json\nfrom freehire_bridge import import_pages\nx=json.load(sys.stdin)\nfor page in x['pages']:\n    meta=page['response']['meta']\n    assert not meta.get('ignored_params') and not meta.get('ignored_values'),meta\nids={j['public_slug'] for p in x['pages'] for j in p['response']['data']}\nassert ids=={'wa-fixture-nl'},ids\nr=import_pages(x['pages'],x['config'])\nassert len(r['candidates'])==1 and r['duplicate_observations']>0,r\nc=r['candidates'][0]\nassert c['identity']=='freehire:wa-fixture-nl',c\nassert c['provider_salary']['salary_min']==48000 and c['provider_salary_source']=='search_enrichment',c\nassert r['verified_count']==0 and not c['salary_verified'] and not c['final_score_authorized'],r\nprint(json.dumps({'native_queries':len(x['pages']),'synthetic_candidates':1,'duplicates':r['duplicate_observations'],'verified_real_roles':0}))",
		payload,
	)
	t.Logf("REAL_DB_INDEX_HTTP_CONTROLLER_PASS %s", fmt.Sprintf("%s", out))
}
