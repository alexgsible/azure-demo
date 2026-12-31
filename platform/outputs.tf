output "resource_group" { value = module.resource_group.name }
output "storage_accounts" { value = { for k, v in module.storage : k => v.name } }
output "function_apps" { value = { for k, v in module.function_app : k => v.name } }
output "function_urls" { value = { for k, v in module.function_app : k => v.url } }
output "web_app_urls" { value = { for k, v in module.web_app : k => v.url } }

# Read by the pipeline when it builds and publishes each site.
output "web_apps" {
  value = {
    for k, v in module.web_app : k => {
      name    = v.name
      api_url = can(local.web_app[k].api) ? module.function_app[local.web_app[k].api].url : ""
    }
  }
}

# Read by scripts/setup_databases.py.
output "sql_access" {
  value = {
    for d in keys(local.database) : d => {
      server = module.sql[0].server_fqdn
      users  = [for k, f in module.function_app : { name = f.identity.name, client_id = f.identity.client_id } if contains(local.uses_database[k], d)]
    }
  }
}
