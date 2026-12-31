variable "name" { type = string }
variable "queue_name" { type = string }
variable "container" { type = string }
variable "storage_account_id" { type = string }
variable "resource_group_name" { type = string }
variable "location" { type = string }
variable "tags" { type = map(string) }

# Upload a CSV -> Event Grid notices -> a message waits here for the function.
resource "azurerm_storage_queue" "this" {
  name               = var.queue_name
  storage_account_id = var.storage_account_id
}

resource "azurerm_eventgrid_system_topic" "this" {
  name                = "evgt-${var.name}"
  resource_group_name = var.resource_group_name
  location            = var.location
  source_resource_id  = var.storage_account_id
  topic_type          = "Microsoft.Storage.StorageAccounts"
  tags                = var.tags

  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_role_assignment" "send" {
  scope                = var.storage_account_id
  role_definition_name = "Storage Queue Data Message Sender"
  principal_id         = azurerm_eventgrid_system_topic.this.identity[0].principal_id
  principal_type       = "ServicePrincipal"
}

# New role assignments take a moment to work, and Event Grid checks at once.
resource "time_sleep" "rbac" {
  depends_on      = [azurerm_role_assignment.send]
  create_duration = "90s"
}

resource "azurerm_eventgrid_system_topic_event_subscription" "this" {
  name                 = "evgs-${var.name}"
  resource_group_name  = var.resource_group_name
  system_topic         = azurerm_eventgrid_system_topic.this.name
  included_event_types = ["Microsoft.Storage.BlobCreated"]

  subject_filter {
    subject_begins_with = "/blobServices/default/containers/${var.container}/blobs/"
    subject_ends_with   = ".csv"
  }

  delivery_identity {
    type = "SystemAssigned"
  }

  storage_queue_endpoint {
    storage_account_id = var.storage_account_id
    queue_name         = azurerm_storage_queue.this.name
  }

  depends_on = [time_sleep.rbac]
}
