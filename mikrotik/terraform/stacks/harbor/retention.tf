resource "harbor_retention_policy" "library" {
  scope    = harbor_project.library.id
  schedule = "Daily"

  rule {
    most_recently_pushed = 20
    repo_matching        = "**"
    tag_matching         = "**"
    untagged_artifacts   = true
  }

  rule {
    always_retain = true
    repo_matching = "**"
    tag_matching  = "{latest,stable}"
  }
}

# Harbor creates a 7-day retention policy on new proxy-cache projects.
# These resources replace that default with an explicit pull-based policy.
resource "harbor_retention_policy" "dockerhub" {
  scope    = harbor_project.dockerhub.id
  schedule = "Daily"

  rule {
    n_days_since_last_pull = 14
    repo_matching          = "**"
    tag_matching           = "**"
    untagged_artifacts     = true
  }
}

resource "harbor_retention_policy" "ghcr" {
  scope    = harbor_project.ghcr.id
  schedule = "Daily"

  rule {
    n_days_since_last_pull = 14
    repo_matching          = "**"
    tag_matching           = "**"
    untagged_artifacts     = true
  }
}
