DOCKER_TAG=reviewer-selector

build: DOCKER_ARGS=
.PHONY: build
build:
	# This symlink is needed for non-TaskCluster/TaskGraph builds to succeed, ignoring extended Dockerfile syntax [0].
	# https://taskcluster-taskgraph.readthedocs.io/en/latest/howto/docker.html#special-dockerfile-syntax
	test -e topsrcdir || ln -sf .. topsrcdir
	docker build -f docker/Dockerfile -t ${DOCKER_TAG} ${DOCKER_ARGS} .

.PHONY: format
format:
	uv run ruff format
	uv run ruff check --fix

.PHONY: requirements
requirements:
	uv lock

.PHONY: upgrade-requirements
upgrade-requirements:
	uv lock --upgrade --exclude-newer $(shell date -I -d '7 days ago')

.PHONY: test
test: ARGS_TESTS?=
test:
	uv sync --group dev
	uv run pytest ${ARGS_TESTS} tests/

.PHONY: test-docker
test-docker: ARGS_TESTS?=
test-docker:
	touch coverage.xml
	docker run --user root --rm --entrypoint bash \
		-v ./coverage.xml:/app/coverage.xml \
		${DOCKER_TAG} \
		-c 'uv sync --group dev && pytest ${ARGS_TESTS} tests/'
