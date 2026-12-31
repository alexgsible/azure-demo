variable "server_name" { type = string }
variable "resource_group_name" { type = string }
variable "location" { type = string }
variable "tags" { type = map(string) }
variable "databases" { type = set(string) }
variable "admin_name" { type = string }
variable "admin_client_id" { type = string }

# No SQL passwords exist: only Microsoft Entra identities can sign in.
resource "azurerm_mssql_server" "this" {
  name                = var.server_name
  resource_group_name = var.resource_group_name
  location            = var.location
  version             = "12.0"
  minimum_tls_version = "1.2"
  tags                = var.tags

  azuread_administrator {
    login_username              = var.admin_name
    object_id                   = var.admin_client_id # SQL expects the client ID for a managed identity
    azuread_authentication_only = true
  }
}

# 0.0.0.0 means "Azure services". It opens the network path for the function app;
# callers still need an identity that the database knows. The pipeline opens its
# own temporary rule in apply.yml.
resource "azurerm_mssql_firewall_rule" "azure" {
  name             = "AllowAzureServices"
  server_id        = azurerm_mssql_server.this.id
  start_ip_address = "0.0.0.0"
  end_ip_address   = "0.0.0.0"
}

# azapi, because azurerm cannot turn on the free offer. AutoPause means the
# database stops for the rest of the month at the free limit instead of billing.
resource "azapi_resource" "database" {
  for_each  = var.databases
  type      = "Microsoft.Sql/servers/databases@2023-08-01"
  name      = each.value
  parent_id = azurerm_mssql_server.this.id
  location  = var.location
  tags      = var.tags

  body = {
    sku = { name = "GP_S_Gen5", tier = "GeneralPurpose", family = "Gen5", capacity = 2 }
    properties = {
      useFreeLimit                     = true
      freeLimitExhaustionBehavior      = "AutoPause"
      minCapacity                      = 0.5
      maxSizeBytes                     = 34359738368
      requestedBackupStorageRedundancy = "Local"
    }
  }
}

output "server_fqdn" { value = azurerm_mssql_server.this.fully_qualified_domain_name }
