.PHONY: report summary all check

# report: built through HTML (the DOCX path silently drops table columns).
# summary: built through DOCX (the HTML path renders it blank on this machine).
# The spacer paragraph is load-bearing: the LibreOffice HTML importer puts the first block on an
# invisible page of its own and clips it, which is how v1.0-v1.3 lost the first line of the title.
report:
	{ echo '<html><head><meta charset="utf-8"><link rel="stylesheet" href="$(CURDIR)/report/style.css"></head><body><p>&nbsp;</p>'; pandoc report/report.md -t html; echo '</body></html>'; } > /tmp/report.html
	soffice --headless --convert-to pdf --outdir /tmp /tmp/report.html
	qpdf /tmp/report.pdf --pages . 2-z -- report/report.pdf
summary:
	pandoc summary/summary.md -o /tmp/summary.docx
	soffice --headless --convert-to pdf --outdir summary /tmp/summary.docx
all: report summary
check:
	./run_all.sh
