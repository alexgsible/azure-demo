output "github_variables" {
  description = "Add these as GitHub Actions repository variables."
  value = {
    AZURE_SUBSCRIPTION_ID = var.subscription_id
    AZURE_TENANT_ID       = data.azurerm_client_config.current.tenant_id
    AZURE_PLAN_CLIENT_ID  = azurerm_user_assigned_identity.github["plan"].client_id
    AZURE_APPLY_CLIENT_ID = azurerm_user_assigned_identity.github["apply"].client_id
    TFSTATE_ACCOUNT       = azurerm_storage_account.state.name
  }
}
