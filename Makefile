GO ?= go

.PHONY: build test contract
build:
	CGO_ENABLED=0 $(GO) build -trimpath -o faravel-log .
test:
	$(GO) test ./...
	$(GO) vet ./...
	node --check web/app.js
contract:
	mkdir -p artifacts
	solc --optimize --evm-version paris --combined-json abi,bin,bin-runtime,hashes contracts/FaravelLog.sol > artifacts/compiled.json
	python3 scripts/artifact.py
