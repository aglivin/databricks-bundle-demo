terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    databricks = {
      source  = "databricks/databricks"
      version = "~> 1.150"
    }
  }
}

provider "azurerm" {
  features {}
}

provider "databricks" {
  host = azurerm_databricks_workspace.shop.workspace_url
}

resource "azurerm_resource_group" "shop" {
  name     = "rg-demo-shop"
  location = "westeurope"
}

resource "azurerm_virtual_network" "shop" {
  name                = "vnet-demo-shop"
  location            = azurerm_resource_group.shop.location
  resource_group_name = azurerm_resource_group.shop.name
  address_space       = ["10.10.0.0/16"]
}

resource "azurerm_network_security_group" "shop" {
  name                = "nsg-demo-shop"
  location            = azurerm_resource_group.shop.location
  resource_group_name = azurerm_resource_group.shop.name
}

resource "azurerm_subnet" "databricks" {
  for_each             = { public = "10.10.1.0/24", private = "10.10.2.0/24" }
  name                 = "snet-${each.key}"
  resource_group_name  = azurerm_resource_group.shop.name
  virtual_network_name = azurerm_virtual_network.shop.name
  address_prefixes     = [each.value]

  delegation {
    name = "databricks"
    service_delegation {
      name = "Microsoft.Databricks/workspaces"
      actions = [
        "Microsoft.Network/virtualNetworks/subnets/join/action",
        "Microsoft.Network/virtualNetworks/subnets/prepareNetworkPolicies/action",
        "Microsoft.Network/virtualNetworks/subnets/unprepareNetworkPolicies/action",
      ]
    }
  }
}

resource "azurerm_subnet_network_security_group_association" "databricks" {
  for_each                  = azurerm_subnet.databricks
  subnet_id                 = each.value.id
  network_security_group_id = azurerm_network_security_group.shop.id
}

resource "azurerm_databricks_workspace" "shop" {
  name                = "dbw-demo-shop"
  location            = azurerm_resource_group.shop.location
  resource_group_name = azurerm_resource_group.shop.name
  sku                 = "premium"

  custom_parameters {
    virtual_network_id                                   = azurerm_virtual_network.shop.id
    public_subnet_name                                   = azurerm_subnet.databricks["public"].name
    private_subnet_name                                  = azurerm_subnet.databricks["private"].name
    public_subnet_network_security_group_association_id  = azurerm_subnet_network_security_group_association.databricks["public"].id
    private_subnet_network_security_group_association_id = azurerm_subnet_network_security_group_association.databricks["private"].id
  }
}

resource "databricks_sql_endpoint" "shop" {
  name             = "shop-warehouse"
  cluster_size     = "2X-Small"
  max_num_clusters = 1
  auto_stop_mins   = 10
}

output "warehouse_id" {
  value = databricks_sql_endpoint.shop.id
}
