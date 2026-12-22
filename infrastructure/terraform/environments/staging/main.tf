terraform {
  required_version = ">= 1.11.4, < 2.0.0"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "= 4.27.0"
    }
  }
  backend "azurerm" {}
}
provider "azurerm" {
  features {}
  subscription_id     = var.subscription_id
  storage_use_azuread = true
}
variable "subscription_id" { type = string }
variable "tenant_id" { type = string }
variable "admin_group_ids" {
  type = list(string)
  validation {
    condition     = length(var.admin_group_ids) > 0 && alltrue([for id in var.admin_group_ids : can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", id))])
    error_message = "Provide at least one valid Entra administrator group UUID."
  }
}
variable "kubernetes_version" {
  type        = string
  description = "Explicit supported AKS version, verified in target region before planning."
}
variable "location" {
  type    = string
  default = "eastus"
}
variable "node_vm_size" {
  type    = string
  default = "Standard_D2s_v5"
}
variable "node_count" {
  type    = number
  default = 1
  validation {
    condition     = var.node_count >= 1 && var.node_count <= 3 && floor(var.node_count) == var.node_count
    error_message = "POC node_count must be an integer from 1 to 3."
  }
}
variable "enable_monitoring" {
  type    = bool
  default = false
}
module "platform" {
  source             = "../../modules/platform"
  environment        = "staging"
  location           = var.location
  tenant_id          = var.tenant_id
  admin_group_ids    = var.admin_group_ids
  kubernetes_version = var.kubernetes_version
  node_vm_size       = var.node_vm_size
  node_count         = var.node_count
  enable_monitoring  = var.enable_monitoring
}
output "cluster_id" { value = module.platform.cluster_id }
output "cluster_name" { value = module.platform.cluster_name }
output "resource_group_name" { value = module.platform.resource_group_name }

