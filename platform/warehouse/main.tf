terraform {
  required_providers {
    databricks = {
      source  = "databricks/databricks"
      version = "~> 1.150"
    }
  }
}

resource "databricks_sql_endpoint" "shop" {
  name                      = "shop-warehouse"
  cluster_size              = "2X-Small"
  max_num_clusters          = 1
  auto_stop_mins            = 10
  enable_serverless_compute = true
}

output "warehouse_id" {
  value = databricks_sql_endpoint.shop.id
}
