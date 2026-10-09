"""Mocked enterprise connectors.

Every function below returns realistic canned data. In production each module
would wrap a real client (Google API, GitHub App, Jenkins API token, Jira /
Confluence Cloud REST, incident.io API, Glean MCP, Zoom OAuth) using the
per-user tokens from the encrypted vault. The demo never touches the network.
"""
