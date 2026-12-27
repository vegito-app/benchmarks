.PHONY: test hermes polystrata suite report publish
test:
	python3 -m unittest -v
	python3 http_bench.py
hermes:
	python3 hermes_bench.py
polystrata:
	python3 loop.py --cycles 1
suite:
	bash suite.sh
report:
	python3 report.py "$(JOB)"
publish:
	python3 publication/publish_suite.py --job "$(JOB)" --publish-reviewed

.PHONY: campaign
campaign:
	python3 -u campaign.py

.PHONY: campaign-notes campaign-release
campaign-notes:
	python3 publication/release_notes.py --run "$(RUN)"
campaign-release:
	python3 publication/release_notes.py --run "$(RUN)" --release
