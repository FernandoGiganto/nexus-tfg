.PHONY: pdf
pdf:
	xelatex -no-shell-escape -halt-on-error -interaction=nonstopmode main.tex
	biber main
	xelatex -no-shell-escape -halt-on-error -interaction=nonstopmode main.tex
	xelatex -no-shell-escape -halt-on-error -interaction=nonstopmode main.tex
	! grep -Eq 'Please rerun Biber|Rerun to get cross-references right|undefined references|undefined citations|Citation .* undefined|Overfull .(h|v)box' main.log
