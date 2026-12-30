data "azurerm_client_config" "current" {}

locals {
  request = jsondecode(file("${path.module}/../teams/${var.team}/${var.environment}.json"))

  storage  = { for s in try(local.request.storage_accounts, []) : s.name => s }
  function = { for f in try(local.request.function_apps, []) : f.name => f }

  prefix = "${local.request.team}-${local.request.environment}"
  # Globally unique names need a suffix that is stable per subscription.
  suffix = substr(sha1(data.azurerm_client_config.current.subscription_id), 0, 5)

  runtime_versions = { python = "3.12", node = "22" }

  tags = {
    team        = local.request.team
    environment = local.request.environment
    managed_by  = "terraform"
  }
}

# The JSON schema is checked in CI; this repeats the key rules for local runs.
resource "terraform_data" "request_checks" {
  lifecycle {
    precondition {
      condition     = local.request.team == var.team && local.request.environment == var.environment
      error_message = "team and environment in the JSON must match its folder and file name."
    }
    precondition {
      condition     = alltrue([for k in keys(local.storage) : can(regex("^[a-z0-9]{2,8}$", k))])
      error_message = "Storage account names must be 2-8 lowercase letters or digits."
    }
  }
}

module "resource_group" {
  source   = "../modules/resource-group"
  name     = "rg-${local.prefix}"
  location = local.request.location
  tags     = local.tags
}

module "storage" {
  source   = "../modules/storage-account"
  for_each = local.storage

  # st + team(8) + env(3) + name(8) + suffix(3) = at most 24 characters
  name                = "st${local.request.team}${local.request.environment}${each.key}${substr(local.suffix, 0, 3)}"
  resource_group_name = module.resource_group.name
  location            = module.resource_group.location
  containers          = toset(try(each.value.containers, []))
  tags                = local.tags
}

resource "azurerm_log_analytics_workspace" "this" {
  name                = "log-${local.prefix}"
  resource_group_name = module.resource_group.name
  location            = module.resource_group.location
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = 0.1
  tags                = local.tags
}

module "function_app" {
  source   = "../modules/function-app"
  for_each = local.function

  name                = "func-${local.prefix}-${each.key}-${local.suffix}"
  host_storage_name   = "stfn${substr(sha1("${local.prefix}-${each.key}-${local.suffix}"), 0, 16)}"
  resource_group_name = module.resource_group.name
  location            = module.resource_group.location
  runtime             = each.value.runtime
  runtime_version     = local.runtime_versions[each.value.runtime]
  max_instances       = try(each.value.max_instances, 2)
  log_workspace_id    = azurerm_log_analytics_workspace.this.id
  tags                = local.tags
}
