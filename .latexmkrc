# No shell escape is needed by this template. SyncTeX lets editors jump between
# sources and PDF.
$pdf_mode = 1;
$pdflatex = 'pdflatex -no-shell-escape -synctex=1 %O %S';
$bibtex = 'bibtex %O %B';
$max_repeat = 6;
$recorder = 1;
$clean_ext = 'hemeta';
