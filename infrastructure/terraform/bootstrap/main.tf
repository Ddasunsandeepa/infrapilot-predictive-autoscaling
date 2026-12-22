terraform {
  required_version = ">= 1.11.4, < 2.0.0"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "= 4.27.0"
    }
  }
}
provider "azurerm" {
  features {}
  subscription_id     = var.subscription_id
  storage_use_azuread = true
}
variable "subscription_id" { type = string }
variable "storage_account_name" { type = string }
variable "allowed_ip_cidrs" {
  type        = list(string)
  description = "Approved Terraform runner public IPv4 addresses/CIDRs; storage denies other clients."
  validation {
    condition = length(var.allowed_ip_cidrs) > 0 && alltrue([
      for address in var.allowed_ip_cidrs :
      can(cidrnetmask(strcontains(address, "/") ? address : "${address}/32")) &&
      try(tonumber(split("/", "${address}/32")[1]) >= 24, false)
    ])
    error_message = "Provide valid IPv4 runner addresses or restricted /24 through /32 IPv4 ranges."
  }
}
variable "location" {
  type    = string
  default = "eastus"
}
resource "azurerm_resource_group" "state" {
  name     = "infrapilot-state-rg"
  location = var.location
}
resource "azurerm_storage_account" "state" {
  name                            = var.storage_account_name
  resource_group_name             = azurerm_resource_group.state.name
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  shared_access_key_enabled       = false
  default_to_oauth_authentication = true
  allow_nested_items_to_be_public = false
  blob_properties {
    versioning_enabled = true
    delete_retention_policy { days = 7 }
  }
  network_rules {
    default_action = "Deny"
    bypass         = ["None"]
    ip_rules       = var.allowed_ip_cidrs
  }
  lifecycle { prevent_destroy = true }
}
resource "azurerm_storage_container" "state" {
  name                  = "tfstate"
  storage_account_id    = azurerm_storage_account.state.id
  container_access_type = "private"
}
output "storage_account_name" { value = azurerm_storage_account.state.name }
output "resource_group_name" { value = azurerm_resource_group.state.name }
