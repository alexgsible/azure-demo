variable "name" { type = string }
variable "host_storage_name" { type = string }
variable "resource_group_name" { type = string }
variable "location" { type = string }
variable "tags" { type = map(string) }
variable "runtime" { type = string }
variable "runtime_version" { type = string }
variable "max_instances" { type = number }
variable "log_workspace_id" { type = string }
variable "allowed_origins" {
  description = "Web app URLs whose browser code may call this function app."
  type        = list(string)
  default     = []
}
variable "extra_settings" {
  type    = map(string)
  default = {}
}

resource "azurerm_user_assigned_identity" "this" {
  name                = "id-${var.name}"
  resource_group_name = var.resource_group_name
  location            = var.location
  tags                = var.tags
}

module "host_storage" {
  source              = "../storage-account"
  name                = var.host_storage_name
  resource_group_name = var.resource_group_name
  location            = var.location
  tags                = var.tags
  containers          = ["deployments"]
}

resource "azurerm_application_insights" "this" {
  name                         = "appi-${var.name}"
  resource_group_name          = var.resource_group_name
  location                     = var.location
  workspace_id                 = var.log_workspace_id
  application_type             = "web"
  local_authentication_enabled = false
  tags                         = var.tags
}

resource "azurerm_role_assignment" "storage" {
  for_each = toset([
    "Storage Blob Data Owner",
    "Storage Queue Data Contributor",
    "Storage Table Data Contributor",
  ])
  scope                = module.host_storage.id
  role_definition_name = each.value
  principal_id         = azurerm_user_assigned_identity.this.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "telemetry" {
  scope                = azurerm_application_insights.this.id
  role_definition_name = "Monitoring Metrics Publisher"
  principal_id         = azurerm_user_assigned_identity.this.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_service_plan" "this" {
  name                = "asp-${var.name}"
  resource_group_name = var.resource_group_name
  location            = var.location
  os_type             = "Linux"
  sku_name            = "FC1"
  tags                = var.tags
}

resource "azurerm_function_app_flex_consumption" "this" {
  name                = var.name
  resource_group_name = var.resource_group_name
  location            = var.location
  service_plan_id     = azurerm_service_plan.this.id
  https_only          = true
  tags                = var.tags

  storage_container_type            = "blobContainer"
  storage_container_endpoint        = "${module.host_storage.blob_endpoint}deployments"
  storage_authentication_type       = "UserAssignedIdentity"
  storage_user_assigned_identity_id = azurerm_user_assigned_identity.this.id

  runtime_name           = var.runtime
  runtime_version        = var.runtime_version
  maximum_instance_count = var.max_instances
  instance_memory_in_mb  = 2048
  http_concurrency       = 16 # Python's default is 1 request at a time per instance

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.this.id]
  }

  app_settings = merge(var.extra_settings, {
    PYTHON_THREADPOOL_THREAD_COUNT = "16" # Matches http_concurrency
    # Tells the Azure SDK which identity to use.
    AZURE_CLIENT_ID   = azurerm_user_assigned_identity.this.client_id
    UPLOADS__clientId = azurerm_user_assigned_identity.this.client_id
    # Blank on purpose: works around the provider injecting a key-based value.
    AzureWebJobsStorage                       = ""
    AzureWebJobsStorage__accountName          = module.host_storage.name
    AzureWebJobsStorage__credential           = "managedidentity"
    AzureWebJobsStorage__clientId             = azurerm_user_assigned_identity.this.client_id
    APPLICATIONINSIGHTS_AUTHENTICATION_STRING = "Authorization=AAD;ClientId=${azurerm_user_assigned_identity.this.client_id}"
  })

  site_config {
    application_insights_connection_string = azurerm_application_insights.this.connection_string

    dynamic "cors" {
      for_each = length(var.allowed_origins) > 0 ? [1] : []
      content {
        allowed_origins = var.allowed_origins
      }
    }
  }

  depends_on = [azurerm_role_assignment.storage]
}

output "name" { value = azurerm_function_app_flex_consumption.this.name }
output "url" { value = "https://${azurerm_function_app_flex_consumption.this.default_hostname}" }
output "identity" {
  value = {
    name         = azurerm_user_assigned_identity.this.name
    client_id    = azurerm_user_assigned_identity.this.client_id
    principal_id = azurerm_user_assigned_identity.this.principal_id
  }
}
