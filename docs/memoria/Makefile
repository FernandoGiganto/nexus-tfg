.PHONY: pdf
pdf:
	pdflatex -halt-on-error -interaction=nonstopmode main.tex
	bibtex main
	pdflatex -halt-on-error -interaction=nonstopmode main.tex
	pdflatex -halt-on-error -interaction=nonstopmode main.tex
	! grep -Eq 'undefined references|undefined citations|Citation .* undefined|Overfull .(h|v)box' main.log
