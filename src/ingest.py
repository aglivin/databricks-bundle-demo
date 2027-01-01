# Databricks notebook source
catalog = dbutils.widgets.get("catalog")
orders = spark.read.table("samples.tpch.orders")
orders.write.mode("overwrite").saveAsTable(f"{catalog}.sales.orders_raw")
