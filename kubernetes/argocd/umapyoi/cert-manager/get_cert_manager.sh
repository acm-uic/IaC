#!/usr/bin/env bash

VERSION=1.21.3

curl -fsSL https://github.com/cert-manager/cert-manager/releases/download/v${VERSION}/cert-manager.yaml \
	-o cert_manager.yaml
