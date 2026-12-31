resource "harbor_robot_account" "library_ci" {
  name        = "library-ci"
  description = "Push and pull images in the library project."
  level       = "project"
  duration    = 90

  permissions {
    kind      = "project"
    namespace = harbor_project.library.name

    access {
      action   = "pull"
      resource = "repository"
    }
    access {
      action   = "push"
      resource = "repository"
    }
  }
}

resource "harbor_robot_account" "cluster_pull" {
  name        = "cluster-pull"
  description = "Pull images from every project, including proxy caches."
  level       = "system"
  duration    = 90

  permissions {
    kind      = "project"
    namespace = "*"

    access {
      action   = "pull"
      resource = "repository"
    }
  }
}
