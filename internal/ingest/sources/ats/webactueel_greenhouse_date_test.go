package ats

import (
	"context"
	"testing"
	"time"

	"github.com/strelov1/freehire/internal/ingest/sources/kit"
	"github.com/strelov1/freehire/internal/platform/externalid"
)

// The exact public-format fixture was also checked against the released Webactueel
// Greenhouse normalizer. updated_at is only a discovery hint, never date proof.
func TestWebactueelGreenhouseOriginalPublication(t *testing.T) {
	fake := &fakeHTTP{body: `{"jobs":[{"id":123,"title":"WordPress Developer","absolute_url":"https://boards.greenhouse.io/fixture/jobs/123","first_published":"2026-11-01T09:00:00Z","updated_at":"2026-12-12T09:00:00Z","location":{"name":"Remote - Netherlands"},"content":"<p>Build WordPress plugins</p>"},{"id":124,"title":"WordPress Developer","absolute_url":"https://boards.greenhouse.io/fixture/jobs/124","updated_at":"2026-12-12T09:00:00Z","location":{"name":"Remote - Netherlands"},"content":"<p>Build WordPress themes</p>"}]}`}
	jobs, err := NewGreenhouse(fake).Fetch(context.Background(), kit.CompanyEntry{Board: "fixture", Company: "Synthetic fixture", Provider: "greenhouse"})
	if err != nil {
		t.Fatal(err)
	}
	if len(jobs) != 2 {
		t.Fatalf("got %d jobs", len(jobs))
	}
	for i, want := range []struct{ id, url, hint string }{
		{"fixture:123", "https://boards.greenhouse.io/fixture/jobs/123", "2026-11-01T09:00:00Z"},
		{"fixture:124", "https://boards.greenhouse.io/fixture/jobs/124", "2026-12-12T09:00:00Z"},
	} {
		j := jobs[i]
		if externalid.Namespace("fixture", j.ExternalID) != want.id || j.URL != want.url {
			t.Fatalf("identity changed: %+v", j)
		}
		if j.PostedAt == nil || j.PostedAt.UTC().Format(time.RFC3339) != want.hint {
			t.Errorf("publication hint for %s: got %v want %s", want.id, j.PostedAt, want.hint)
		}
	}
}
