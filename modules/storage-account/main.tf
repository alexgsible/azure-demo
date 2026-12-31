variable "name" { type = string }
variable "resource_group_name" { type = string }
variable "location" { type = string }
variable "tags" { type = map(string) }
variable "containers" {
  type    = set(string)
  default = []
}

# Security settings are fixed here so dev teams cannot turn them off.
resource "azurerm_storage_account" "this" {
  name                            = var.name
  resource_group_name             = var.resource_group_name
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  shared_access_key_enabled       = false
  default_to_oauth_authentication = true
  allow_nested_items_to_be_public = false
  tags                            = var.tags
}

resource "azurerm_storage_container" "this" {
  for_each           = var.containers
  name               = each.value
  storage_account_id = azurerm_storage_account.this.id
}

output "id" { value = azurerm_storage_account.this.id }
output "name" { value = azurerm_storage_account.this.name }
output "queue_endpoint" { value = azurerm_storage_account.this.primary_queue_endpoint }
output "blob_endpoint" { value = azurerm_storage_account.this.primary_blob_endpoint }
