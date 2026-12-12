.PHONY: test dev build fmt

test:
	python3 -m pytest

dev:
	docker compose up --build

build:
	docker build -t rateboard-backend:local apps/backend
	docker build -t rateboard-frontend:local apps/frontend

fmt:
	terraform fmt -recursive infra
