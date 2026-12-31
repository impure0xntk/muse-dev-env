REPOS ?= nixos-base home-manager-base nix-lib nix-pkgs muse-nix-env muse-dev-env

.PHONY: setup verify keys
setup:
	./scripts/setup.sh $(REPOS)

verify:
	@for repo in $(REPOS); do \
		echo "== $$repo"; \
		git ls-remote git@github-$$repo:impure0xntk/$$repo.git HEAD || true; \
	done

keys:
	@for repo in $(REPOS); do \
		echo "== $$repo"; \
		cat $$HOME/.ssh/deploy/$$repo.pub 2>/dev/null || echo "(no key)"; \
	done
