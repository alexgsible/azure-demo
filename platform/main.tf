data "azurerm_client_config" "current" {}

locals {
  request = jsondecode(file("${path.module}/../teams/${var.team}/${var.environment}.json"))

  storage  = { for s in try(local.request.storage_accounts, []) : s.name => s }
  function = { for f in try(local.request.function_apps, []) : f.name => f }
  database = { for d in try(local.request.databases, []) : d.name => d }
  web_app  = { for w in try(local.request.web_apps, []) : w.name => w }

  # Each function's "uses" list, split into storage accounts and databases.
  uses_storage  = { for k, f in local.function : k => [for u in try(f.uses, []) : u if contains(keys(local.storage), u)] }
  uses_database = { for k, f in local.function : k => [for u in try(f.uses, []) : u if contains(keys(local.database), u)] }

  # "on_upload": "nfldata/raw" means "run when a CSV lands in that container".
  uploads = {
    for k, f in local.function : k => {
      storage   = split("/", f.on_upload)[0]
      container = split("/", f.on_upload)[1]
    } if can(f.on_upload)
  }
  storage_links = merge([for f, names in local.uses_storage : { for s in names : "${f}-${s}" => { function = f, storage = s } }]...)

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
    precondition {
      condition     = length(setintersection(keys(local.storage), keys(local.database))) == 0
      error_message = "A storage account and a database cannot share a name."
    }
    precondition {
      condition = alltrue(flatten([
        [for f in local.function : [for u in try(f.uses, []) : contains(concat(keys(local.storage), keys(local.database)), u)]],
        [for w in local.web_app : contains(keys(local.function), w.api) if can(w.api)],
      ]))
      error_message = "Every name in uses or api must be defined in the same JSON file."
    }
    precondition {
      condition = alltrue([for k, u in local.uploads :
        contains(local.uses_storage[k], u.storage) && contains(try(local.storage[u.storage].containers, []), u.container)
      ])
      error_message = "on_upload must name a container of a storage account that the function uses."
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
  allowed_origins     = [for k, w in local.web_app : module.web_app[k].url if try(w.api, "") == each.key]

  # Where to find what the function uses. These are addresses, not secrets.
  extra_settings = merge(
    { for s in local.uses_storage[each.key] : "STORAGE_${upper(s)}_URL" => module.storage[s].blob_endpoint },
    { for d in local.uses_database[each.key] : "SQL_${upper(d)}_SERVER" => module.sql[0].server_fqdn },
    { for d in local.uses_database[each.key] : "SQL_${upper(d)}_DATABASE" => d },
    can(local.uploads[each.key]) ? {
      UPLOADS_QUEUE            = "uploads-${each.key}"
      UPLOADS__queueServiceUri = module.storage[local.uploads[each.key].storage].queue_endpoint
      UPLOADS__credential      = "managedidentity"
    } : {},
  )
  tags = local.tags
}

# Lets a function read and write the storage accounts it lists in "uses".
resource "azurerm_role_assignment" "function_storage" {
  for_each             = local.storage_links
  scope                = module.storage[each.value.storage].id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = module.function_app[each.value.function].identity.principal_id
  principal_type       = "ServicePrincipal"
}

module "upload_events" {
  source   = "../modules/upload-events"
  for_each = local.uploads

  name                = "${local.prefix}-${each.key}"
  queue_name          = "uploads-${each.key}"
  container           = each.value.container
  storage_account_id  = module.storage[each.value.storage].id
  resource_group_name = module.resource_group.name
  location            = module.resource_group.location
  tags                = local.tags
}

# Lets a function pick up its upload messages.
resource "azurerm_role_assignment" "function_uploads" {
  for_each             = local.uploads
  scope                = module.storage[each.value.storage].id
  role_definition_name = "Storage Queue Data Contributor"
  principal_id         = module.function_app[each.key].identity.principal_id
  principal_type       = "ServicePrincipal"
}

# The pipeline's identity (from bootstrap) administers SQL, so it can grant
# functions access after apply: see scripts/setup_databases.py.
data "azurerm_user_assigned_identity" "pipeline" {
  name                = "id-github-apply"
  resource_group_name = "rg-tfstate"
}

module "sql" {
  source = "../modules/sql"
  count  = length(local.database) > 0 ? 1 : 0

  server_name         = "sql-${local.prefix}-${local.suffix}"
  resource_group_name = module.resource_group.name
  location            = module.resource_group.location
  databases           = toset(keys(local.database))
  admin_name          = data.azurerm_user_assigned_identity.pipeline.name
  admin_client_id     = data.azurerm_user_assigned_identity.pipeline.client_id
  tags                = local.tags
}

module "web_app" {
  source   = "../modules/web-app"
  for_each = local.web_app

  name                = "web-${local.prefix}-${each.key}"
  resource_group_name = module.resource_group.name
  location            = module.resource_group.location
  tags                = local.tags
}
