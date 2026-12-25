# ABOUTME: GitHub branch ruleset as code. Authoritative Layer 1 server-side gate.
# ABOUTME: Edit 'repository' to match your repo name. Needs GITHUB_OWNER set, and gh signed in as the repo's admin or a GITHUB_TOKEN of theirs.

terraform {
  required_providers {
    github = {
      source  = "integrations/github"
      version = "~> 6.0"
    }
  }
}

resource "github_repository_ruleset" "main_protection" {
  name        = "protect-main"
  repository  = "DevOpsDaysAtlanta_2026_Cluster_Destruction_Ignite"
  target      = "branch"
  enforcement = "active"

  conditions {
    ref_name {
      # The kit's workflows check pull requests into main and no other branch.
      include = ["refs/heads/main"]
      exclude = []
    }
  }

  rules {
    deletion                = true
    non_fast_forward        = true
    required_linear_history = true
    # Uncomment once every contributor signs commits. One unsigned commit in a pull
    # request blocks its merge, a squash merge included.
    # required_signatures = true

    pull_request {
      required_approving_review_count   = 1
      require_code_owner_review         = true
      require_last_push_approval        = true
      dismiss_stale_reviews_on_push     = true
      required_review_thread_resolution = true
    }

    required_status_checks {
      strict_required_status_checks_policy = true
      # GitHub names a check for its job alone. Add one here only if its job runs
      # on every pull request, because a check that never reports blocks the merge.
      required_check {
        context        = "checkov"
        integration_id = 15368
      }
      required_check {
        context        = "trivy-fs"
        integration_id = 15368
      }
      required_check {
        context        = "gitleaks"
        integration_id = 15368
      }
      required_check {
        context        = "kube-linter"
        integration_id = 15368
      }
      required_check {
        context        = "kyverno"
        integration_id = 15368
      }
      required_check {
        context        = "title"
        integration_id = 15368
      }
    }

    # GitHub offers a merge queue only to an organization: in a public repo, or in
    # a private one on Enterprise Cloud. If yours has it, uncomment this.
    # merge_queue {
    #   check_response_timeout_minutes = 60
    #   grouping_strategy              = "ALLGREEN"
    #   max_entries_to_build           = 5
    #   merge_method                   = "SQUASH"
    # }
  }
}
