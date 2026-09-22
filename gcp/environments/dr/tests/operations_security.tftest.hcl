mock_provider "google" {}

variables {
  project_id       = "unit-test-project"
  bastion_image    = "projects/unit-images/global/images/bastion-v1"
  operator_members = ["group:operators@example.invalid"]
}

run "create_profile_compatibility" {
  command = plan
  assert {
    condition     = contains(module.security.bastion_roles, "roles/container.admin") && length(module.security.bastion_operations_permissions) == 0
    error_message = "Default create profile must preserve existing bootstrap IAM."
  }
}

run "operations_profile" {
  command = plan
  variables { bastion_iam_profile = "operations" }
  assert {
    condition = !contains(module.security.bastion_roles, "roles/container.admin") && alltrue([
      for permission in ["container.clusters.get", "container.clusters.getCredentials", "container.clusters.connect", "container.clusters.update", "container.operations.get"] : contains(module.security.bastion_operations_permissions, permission)
    ])
    error_message = "Operations must retain credentials/connect/resize and remove container.admin."
  }
  assert {
    condition     = !contains(module.security.bastion_operations_permissions, "container.clusters.create") && !contains(module.security.bastion_operations_permissions, "container.clusters.delete")
    error_message = "Operations must not create/delete clusters."
  }
}

run "invalid_profile" {
  command = plan
  variables { bastion_iam_profile = "admin" }
  expect_failures = [var.bastion_iam_profile]
}

run "waf_preview" {
  command = plan
  variables {
    bastion_enabled = true
    edge_enabled    = true
    service_domain  = "emr.example.com"
  }
  assert {
    condition     = length(module.platform.waf_rules) == 2 && alltrue([for rule in module.platform.waf_rules : rule.preview && rule.action == "deny(403)" && rule.priority < 1000 && strcontains(rule.expression, "'sensitivity': 1")])
    error_message = "SQLi/XSS must precede throttle and begin in preview at sensitivity 1."
  }
  assert {
    condition     = alltrue([for ruleset in ["sqli-v33-stable", "xss-v33-stable"] : anytrue([for rule in module.platform.waf_rules : strcontains(rule.expression, ruleset)])])
    error_message = "Both SQLi and XSS WAF sets are required."
  }
}

run "waf_enforcement" {
  command = plan
  variables {
    bastion_enabled = true
    edge_enabled    = true
    service_domain  = "emr.example.com"
    waf_preview     = false
    waf_sensitivity = 2
  }
  assert {
    condition     = alltrue([for rule in module.platform.waf_rules : !rule.preview && rule.action == "deny(403)" && strcontains(rule.expression, "'sensitivity': 2")])
    error_message = "Explicit enforcement must deny matching requests and honor sensitivity."
  }
}

run "invalid_sensitivity" {
  command = plan
  variables { waf_sensitivity = 0 }
  expect_failures = [var.waf_sensitivity]
}
