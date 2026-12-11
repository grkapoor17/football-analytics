"""Shared football data layer: API-Football ingest into a raw (bronze) store.

Used by every project in this repo. Runs locally (LocalStore) or on AWS Lambda
(S3Store), orchestrated by Step Functions.
"""
