package mcpapp

import (
	"context"
	"net/http"
	"regexp"
	"slices"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// This candidate is deliberately not mounted by the application router. The existing
// owner-authenticated NovaCloud gateway must supply authorization and the current
// private Config's maximum original-posting age before it can be mounted.
type webactueelReader interface {
	SearchJobs(context.Context, SearchInput) (SearchJobsResult, error)
	JobDetail(context.Context, string) (JobResult, error)
	CheckJobsOpen(context.Context, []string) ([]JobOpenState, error)
}

type webactueelSearchInput struct {
	Term string `json:"term" jsonschema:"one of WordPress, WooCommerce, Elementor, Gutenberg, ACF, Advanced Custom Fields"`
	Limit int `json:"limit" jsonschema:"page size from 1 to 50"`
	Offset int `json:"offset" jsonschema:"nonnegative offset, with offset plus limit at most 10000"`
}

type webactueelOpenInput struct {
	Slugs []string `json:"slugs" jsonschema:"1 to 50 distinct posting identifiers returned by the catalogue"`
}

// Results from the catalogue cannot promote themselves to a verified match.
type webactueelObservation[T any] struct {
	VerificationStatus string `json:"verification_status"`
	VerifiedCount int `json:"verified_count"`
	FinalScoreAuthorized bool `json:"final_score_authorized"`
	Data T `json:"data"`
}

var webactueelTerms = []string{"WordPress", "WooCommerce", "Elementor", "Gutenberg", "ACF", "Advanced Custom Fields"}
var webactueelSlug = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{0,199}$`)

func webactueelResult[T any](data T, err error) (*mcp.CallToolResult, webactueelObservation[T], error) {
	return toolResult(webactueelObservation[T]{
		VerificationStatus: "discovery_only", VerifiedCount: 0, FinalScoreAuthorized: false, Data: data,
	}, err)
}

func webactueelReject[T any]() (*mcp.CallToolResult, webactueelObservation[T], error) {
	return &mcp.CallToolResult{
		IsError: true,
		Content: []mcp.Content{&mcp.TextContent{Text: "invalid or out-of-scope catalogue input"}},
	}, webactueelObservation[T]{}, nil
}

func webactueelTool(name, title, description string) *mcp.Tool {
	return &mcp.Tool{Name: name, Title: title, Description: description, Annotations: ReadOnly(),
		Meta: mcp.Meta{"securitySchemes": oauthOnly}}
}

// Register only these three capabilities. Do not construct the mixed account server,
// forward arbitrary tool names, add account prompts, or expose a general HTTP proxy.
func newWebactueelReadOnlyServer(r webactueelReader, days int) *mcp.Server {
	server := mcp.NewServer(&mcp.Implementation{Name: "webactueel-freehire-readonly", Version: "0.1"},
		&mcp.ServerOptions{
			Instructions: "Manual catalogue discovery only. Apply the current private Register criteria and specialist review independently. Provider dates, geography, salary and open status are unverified hints. No applications, profile changes, scheduling or account actions. Never relax the criteria.",
			Capabilities: &mcp.ServerCapabilities{Tools: &mcp.ToolCapabilities{}},
		})
	mcp.AddTool(server, webactueelTool("search_jobs", "Search WordPress vacancies", "Read one bounded catalogue page for an approved WordPress term. All results are provisional; the private Register controls eligibility."),
		func(ctx context.Context, _ *mcp.CallToolRequest, in webactueelSearchInput) (*mcp.CallToolResult, webactueelObservation[SearchJobsResult], error) {
			if days < 1 || days > 14 || !slices.Contains(webactueelTerms, in.Term) || in.Limit < 1 || in.Limit > 50 || in.Offset < 0 || in.Offset > 10000-in.Limit {
				return webactueelReject[SearchJobsResult]()
			}
			out, err := r.SearchJobs(ctx, SearchInput{Query: in.Term, Countries: stringList{"NL"}, Regions: stringList{"eu", "global"}, WorkMode: stringList{"remote"}, PostedWithinDays: days, Limit: in.Limit, Offset: in.Offset})
			return webactueelResult(out, err)
		})
	mcp.AddTool(server, webactueelTool("get_job", "Read a vacancy", "Read public catalogue detail by a posting identifier. Not official employer verification."),
		func(ctx context.Context, _ *mcp.CallToolRequest, in JobDetailInput) (*mcp.CallToolResult, webactueelObservation[JobResult], error) {
			if !webactueelSlug.MatchString(in.Slug) {
				return webactueelReject[JobResult]()
			}
			out, err := r.JobDetail(ctx, in.Slug)
			return webactueelResult(out, err)
		})
	mcp.AddTool(server, webactueelTool("check_jobs_open", "Read catalogue liveness", "Read observed open/closed status of at most 50 distinct public catalogue identifiers. Does not verify the employer's current posting."),
		func(ctx context.Context, _ *mcp.CallToolRequest, in webactueelOpenInput) (*mcp.CallToolResult, webactueelObservation[JobsOpenResult], error) {
			if len(in.Slugs) == 0 || len(in.Slugs) > 50 {
				return webactueelReject[JobsOpenResult]()
			}
			seen := make(map[string]bool, len(in.Slugs))
			for _, slug := range in.Slugs {
				if !webactueelSlug.MatchString(slug) || seen[slug] {
					return webactueelReject[JobsOpenResult]()
				}
				seen[slug] = true
			}
			states, err := r.CheckJobsOpen(ctx, in.Slugs)
			return webactueelResult(JobsOpenResult{Jobs: states}, err)
		})
	return server
}

// WebactueelReadOnlyHandler is an unmounted transport candidate. authorize MUST validate
// the owner credential/identity on every request, not merely a client-supplied header.
// postingDays MUST resolve the current private Config (no defaults or model input).
// Neither callback may be omitted. Invalid or unavailable policy fails closed.
// The owner gateway must enforce its existing Origin, egress and rate-limit contract.
func WebactueelReadOnlyHandler(r webactueelReader, authorize func(*http.Request) bool, postingDays func(*http.Request) (int, error)) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		if authorize == nil || !authorize(req) {
			http.Error(w, "authorization required", http.StatusUnauthorized)
			return
		}
		if postingDays == nil || r == nil {
			http.Error(w, "catalogue policy unavailable", http.StatusServiceUnavailable)
			return
		}
		days, err := postingDays(req)
		if err != nil || days < 1 || days > 14 {
			http.Error(w, "catalogue policy unavailable", http.StatusServiceUnavailable)
			return
		}
		req.Body = http.MaxBytesReader(w, req.Body, 65536)
		StatelessHandler(func() *mcp.Server { return newWebactueelReadOnlyServer(r, days) }).ServeHTTP(w, req)
	})
}
