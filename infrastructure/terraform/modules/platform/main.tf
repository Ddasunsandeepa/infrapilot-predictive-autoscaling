variable "environment" { type = string }
variable "location" { type = string }
variable "tenant_id" { type = string }
variable "admin_group_ids" { type = list(string) }
variable "kubernetes_version" { type = string }
variable "node_vm_size" { type = string }
variable "node_count" { type = number }
variable "enable_monitoring" { type = bool }

locals {
  name = "infrapilot-${var.environment}"
  tags = { project = "infrapilot", environment = var.environment, managed_by = "terraform" }
}
resource "azurerm_resource_group" "main" {
  name     = "${local.name}-rg"
  location = var.location
  tags     = local.tags
}
module "networking" {
  source              = "../networking"
  name                = local.name
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  address_space       = ["10.40.0.0/16"]
  aks_subnet_prefix   = "10.40.0.0/22"
  tags                = local.tags
}
module "identity" {
  source              = "../identity"
  name                = local.name
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  subnet_id           = module.networking.subnet_id
  tags                = local.tags
}
module "monitoring" {
  source              = "../monitoring"
  name                = local.name
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  enabled             = var.enable_monitoring
  tags                = local.tags
}
module "aks" {
  source              = "../aks"
  name                = local.name
  resource_group_name = azurerm_resource_group.main.name
  location            = var.location
  subnet_id           = module.networking.subnet_id
  identity_id         = module.identity.id
  tenant_id           = var.tenant_id
  admin_group_ids     = var.admin_group_ids
  kubernetes_version  = var.kubernetes_version
  node_vm_size        = var.node_vm_size
  node_count          = var.node_count
  workspace_id        = module.monitoring.workspace_id
  tags                = local.tags
}
output "cluster_id" { value = module.aks.id }
output "cluster_name" { value = module.aks.name }
output "resource_group_name" { value = azurerm_resource_group.main.name }
