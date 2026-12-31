# Run once from your own machine with `az login`. Creates the state storage,
# the two GitHub identities and the budget alert. Uses local state on purpose:
# the remote backend cannot exist before this has run. Keep that file safe.

terraform {
  required_version = ">= 1.9"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }
    random  = { source = "hashicorp/random", version = "~> 3.6" }
    time    = { source = "hashicorp/time", version = "~> 0.12" }
  }
}

provider "azurerm" {
  subscription_id                 = var.subscription_id
  storage_use_azuread             = true
  resource_provider_registrations = "none"
  resource_providers_to_register = [
    "Microsoft.Storage", "Microsoft.Web", "Microsoft.App", "microsoft.insights",
    "Microsoft.OperationalInsights", "Microsoft.ManagedIdentity", "Microsoft.Consumption",
    "Microsoft.Sql", "Microsoft.EventGrid",
  ]
  features {}
}

data "azurerm_client_config" "current" {}

locals {
  sub_scope = "/subscriptions/${var.subscription_id}"
  data_roles = {
    apply = ["Storage Blob Data Contributor", "Storage Queue Data Contributor"]
    plan  = ["Reader", "Storage Blob Data Reader", "Storage Queue Data Reader"]
  }
  # The only roles the pipeline is allowed to hand out.
  assignable_role_ids = join(", ", [
    "b7e6dc6d-f1e8-4753-8033-0f276bb0955b", # Storage Blob Data Owner
    "ba92f5b4-2d11-453d-a403-e96b0029c9fe", # Storage Blob Data Contributor
    "974c5e8b-45b9-4653-ba55-5f855dd0fb88", # Storage Queue Data Contributor
    "c6a89b2d-59bc-44d0-9896-0f6e12d7b80a", # Storage Queue Data Message Sender
    "0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3", # Storage Table Data Contributor
    "3913510d-42f4-4e42-8a64-420c390055eb", # Monitoring Metrics Publisher
  ])
}

# You need data-plane access before a key-less storage account can be created.
resource "azurerm_role_assignment" "me" {
  for_each             = toset(local.data_roles.apply)
  scope                = local.sub_scope
  role_definition_name = each.value
  principal_id         = data.azurerm_client_config.current.object_id
}

resource "time_sleep" "rbac" {
  depends_on      = [azurerm_role_assignment.me]
  create_duration = "90s"
}

resource "random_string" "suffix" {
  length  = 6
  upper   = false
  special = false
}

resource "azurerm_resource_group" "state" {
  name     = "rg-tfstate"
  location = var.location
}

resource "azurerm_storage_account" "state" {
  name                            = "sttfstate${random_string.suffix.result}"
  resource_group_name             = azurerm_resource_group.state.name
  location                        = azurerm_resource_group.state.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  shared_access_key_enabled       = false
  default_to_oauth_authentication = true
  allow_nested_items_to_be_public = false

  blob_properties {
    versioning_enabled = true
    delete_retention_policy {
      days = 7
    }
  }

  depends_on = [time_sleep.rbac]
}

resource "azurerm_storage_container" "state" {
  name               = "tfstate"
  storage_account_id = azurerm_storage_account.state.id
}

resource "azurerm_user_assigned_identity" "github" {
  for_each            = toset(["plan", "apply"])
  name                = "id-github-${each.key}"
  resource_group_name = azurerm_resource_group.state.name
  location            = azurerm_resource_group.state.location
}

resource "azurerm_federated_identity_credential" "github" {
  for_each = {
    plan  = "pull_request"
    apply = "environment:dev"
  }
  name                      = "github-${each.key}"
  user_assigned_identity_id = azurerm_user_assigned_identity.github[each.key].id
  issuer                    = "https://token.actions.githubusercontent.com"
  audience                  = ["api://AzureADTokenExchange"]
  subject                   = "${var.github_subject_prefix}:${each.value}"
}

resource "azurerm_role_assignment" "plan" {
  for_each             = toset(local.data_roles.plan)
  scope                = local.sub_scope
  role_definition_name = each.value
  principal_id         = azurerm_user_assigned_identity.github["plan"].principal_id
  principal_type       = "ServicePrincipal"
}

# Reader cannot list app settings, keys or web app secrets, which `terraform plan` needs to do.
resource "azurerm_role_definition" "plan_extra" {
  name  = "terraform-plan-extra-${random_string.suffix.result}"
  scope = local.sub_scope
  permissions {
    actions = [
      "Microsoft.Web/sites/config/list/action",
      "Microsoft.Storage/storageAccounts/listKeys/action",
      "Microsoft.Web/staticSites/listsecrets/action",
      "Microsoft.Web/staticSites/listappsettings/action",
      "Microsoft.EventGrid/systemTopics/eventSubscriptions/getFullUrl/action",
      "Microsoft.EventGrid/systemTopics/eventSubscriptions/getDeliveryAttributes/action",
    ]
  }
  assignable_scopes = [local.sub_scope]
}

resource "azurerm_role_assignment" "plan_extra" {
  scope              = local.sub_scope
  role_definition_id = azurerm_role_definition.plan_extra.role_definition_resource_id
  principal_id       = azurerm_user_assigned_identity.github["plan"].principal_id
  principal_type     = "ServicePrincipal"
}

resource "azurerm_role_assignment" "apply" {
  for_each             = toset(concat(["Contributor"], local.data_roles.apply))
  scope                = local.sub_scope
  role_definition_name = each.value
  principal_id         = azurerm_user_assigned_identity.github["apply"].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "apply_rbac" {
  scope                = local.sub_scope
  role_definition_name = "Role Based Access Control Administrator"
  principal_id         = azurerm_user_assigned_identity.github["apply"].principal_id
  principal_type       = "ServicePrincipal"
  condition_version    = "2.0"
  condition            = <<-COND
    (
      (!(ActionMatches{'Microsoft.Authorization/roleAssignments/write'}))
      OR
      (@Request[Microsoft.Authorization/roleAssignments:RoleDefinitionId] ForAnyOfAnyValues:GuidEquals {${local.assignable_role_ids}}
       AND @Request[Microsoft.Authorization/roleAssignments:PrincipalType] ForAnyOfAnyValues:StringEqualsIgnoreCase {'ServicePrincipal'})
    )
    AND
    (
      (!(ActionMatches{'Microsoft.Authorization/roleAssignments/delete'}))
      OR
      (@Resource[Microsoft.Authorization/roleAssignments:RoleDefinitionId] ForAnyOfAnyValues:GuidEquals {${local.assignable_role_ids}})
    )
  COND
}

# Alerts only. A budget does NOT stop spending.
resource "azurerm_consumption_budget_subscription" "this" {
  count           = var.budget_email == "" ? 0 : 1
  name            = "budget-terraform-demo"
  subscription_id = local.sub_scope
  amount          = var.budget_amount
  time_grain      = "Monthly"

  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", timestamp())
  }

  dynamic "notification" {
    for_each = [50, 90]
    content {
      operator       = "GreaterThan"
      threshold      = notification.value
      contact_emails = [var.budget_email]
    }
  }

  lifecycle {
    ignore_changes = [time_period]
  }
}
