# report: built through HTML (the DOCX path silently drops table columns).
# summary: built through DOCX (the HTML path renders it blank on this machine).
report:
	pandoc report/report.md -o /tmp/report.html --standalone --css=report/style.css --metadata title=" "
	soffice --headless --convert-to pdf --outdir report /tmp/report.html
summary:
	pandoc summary/summary.md -o /tmp/summary.docx
	soffice --headless --convert-to pdf --outdir summary /tmp/summary.docx
all: report summary
check:
	./run_all.sh
