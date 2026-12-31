variable "name" { type = string }
variable "resource_group_name" { type = string }
variable "location" { type = string }
variable "tags" { type = map(string) }

# Hosts the built files of a front end such as React. The Free plan has no cost.
resource "azurerm_static_web_app" "this" {
  name                = var.name
  resource_group_name = var.resource_group_name
  location            = var.location
  sku_tier            = "Free"
  sku_size            = "Free"
  tags                = var.tags
}

output "name" { value = azurerm_static_web_app.this.name }
output "url" { value = "https://${azurerm_static_web_app.this.default_host_name}" }
