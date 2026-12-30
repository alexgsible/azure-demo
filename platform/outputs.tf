output "resource_group" { value = module.resource_group.name }
output "storage_accounts" { value = { for k, v in module.storage : k => v.name } }
output "function_apps" { value = { for k, v in module.function_app : k => v.name } }
