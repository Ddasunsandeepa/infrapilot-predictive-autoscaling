variable "name" { type = string }
variable "location" { type = string }
variable "resource_group_name" { type = string }
variable "enabled" { type = bool }
variable "tags" { type = map(string) }

resource "azurerm_log_analytics_workspace" "main" {
  count               = var.enabled ? 1 : 0
  name                = "${var.name}-logs"
  location            = var.location
  resource_group_name = var.resource_group_name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = 1
  tags                = var.tags
}
output "workspace_id" { value = var.enabled ? azurerm_log_analytics_workspace.main[0].id : null }
