# Databricks notebook source
catalog = dbutils.widgets.get("catalog")
orders = spark.read.table(f"{catalog}.sales.orders_raw")
clean = orders.dropDuplicates(["o_orderkey"])
clean.write.mode("overwrite").saveAsTable(f"{catalog}.sales.orders")
