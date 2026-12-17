"""Curated Integration Spec for Calendly API v2.
Every item was checked by hand against developer.calendly.com on 16-17 Dec 2026.
This is the DEMO-MODE analysis result. Live mode (llm.py) produces the same shape."""
D = "https://developer.calendly.com"
SPEC = {
    "app": "Calendly",
    "source": "curated-verified",
    "base_url": "https://api.calendly.com",
    "auth": [
        {"type": "personal_access_token", "header": "Authorization", "scheme": "Bearer",
         "source": D + "/docs/authentication/scopes"},
        {"type": "oauth2", "header": "Authorization", "scheme": "Bearer",
         "source": D + "/docs/authentication/scopes",
         "note": "New tokens/apps need scopes to be requested and approved"},
    ],
    "pagination": {
        "style": "cursor", "request_params": ["count", "page_token"],
        "next_url_path": "pagination.next_page", "next_token_path": "pagination.next_page_token",
        "note": "Follow next_page exactly; null means last page. Max count of 100 is from a community SDK, not confirmed in official text.",
        "source": D + "/api-docs/api-conventions"},
    "rate_limit": {
        "free": "50 requests/user/minute", "paid": "500 requests/user/minute",
        "status": 429, "headers": ["X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset"],
        "advice": "Wait X-RateLimit-Reset seconds (or Retry-After if present); use exponential backoff",
        "source": D + "/api-docs/overview/rate-limits"},
    "endpoints": [
        {"id": "me", "method": "GET", "path": "/users/me", "purpose": "Current user and organization URI",
         "scope": "users:read", "confidence": "high", "plan": "all",
         "source": D + "/docs/api-guides/how-to-find-the-organization-or-user-uri"},
        {"id": "members", "method": "GET", "path": "/organization_memberships", "purpose": "List members (users) of an organization",
         "scope": "organizations:read", "params": ["organization", "user", "count", "page_token"], "confidence": "high", "plan": "all",
         "source": D + "/api-docs/calendly-api/organizations/list-organization-memberships"},
        {"id": "events", "method": "GET", "path": "/scheduled_events", "purpose": "Usage proxy: scheduled events per host user",
         "scope": "scheduled_events:read", "params": ["organization", "user", "status", "min_start_time", "max_start_time", "sort", "count", "page_token"],
         "confidence": "medium", "plan": "organization filter needs admin/owner",
         "note": "No dedicated usage endpoint exists; events are a proxy",
         "source": D + "/api-docs/calendly-api/scheduled-events/list-scheduled-events"},
        {"id": "activity", "method": "GET", "path": "/activity_log_entries", "purpose": "Admin activity log",
         "scope": "activity_log:read", "params": ["count", "page_token", "namespace"], "confidence": "medium", "plan": "Enterprise only",
         "source": D + "/api-docs/calendly-api/activity-log/list-activity-log-entries"},
        {"id": "webhook_create", "method": "POST", "path": "/webhook_subscriptions", "purpose": "Create webhook subscription",
         "scope": "webhooks:write", "confidence": "high", "plan": "paid",
         "source": D + "/docs/webhooks/overview"},
    ],
}
