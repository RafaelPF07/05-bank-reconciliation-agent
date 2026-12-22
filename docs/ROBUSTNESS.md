# Robustness study

**All data here is synthetic.** The damage rates are guesses. The tables show which faults hurt the matcher, not how often real books have them.

Method, fixed before the runs (D-021, D-022 in `DECISIONS.md`): twenty seeds of 12 months, each damaged in one way at a time by `src/fernrec/synth/corrupt.py`. A line is wrong unless its set of links is exactly right. The interval resamples whole seeds. Where no error was seen it shows 0 to 0, which does not mean the true rate is zero: 0 in 3,600 lines still allows up to about 0.1%.

## Final matcher, seeds 960 to 979

These seeds were named before they were run, and nothing was changed after.

### Stress set (main result)

| Damage | Rows hit | Auto-match rate | Wrong / auto-matched lines | Accuracy | Error rate, 95% interval | Not matched, but right answer queued |
|---|---|---|---|---|---|---|
| No added damage | 0% | 79.8% | 0 / 3,667 | 100.00% | 0.00% to 0.00% | 653 / 926 |
| No reference on the payment | 5% | 79.5% | 0 / 3,651 | 100.00% | 0.00% to 0.00% | 663 / 942 |
| No reference on the payment | 15% | 78.6% | 0 / 3,611 | 100.00% | 0.00% to 0.00% | 685 / 982 |
| No reference on the payment | 30% | 77.1% | 0 / 3,540 | 100.00% | 0.00% to 0.00% | 736 / 1,053 |
| Two digits swapped in the reference | 5% | 78.2% | 0 / 3,590 | 100.00% | 0.00% to 0.00% | 715 / 1,003 |
| Two digits swapped in the reference | 15% | 73.9% | 0 / 3,392 | 100.00% | 0.00% to 0.00% | 869 / 1,201 |
| Two digits swapped in the reference | 30% | 68.2% | 0 / 3,133 | 100.00% | 0.00% to 0.00% | 1,078 / 1,460 |
| Payee is an unknown trading name | 5% | 78.1% | 0 / 3,586 | 100.00% | 0.00% to 0.00% | 685 / 1,007 |
| Payee is an unknown trading name | 15% | 73.9% | 0 / 3,395 | 100.00% | 0.00% to 0.00% | 763 / 1,198 |
| Payee is an unknown trading name | 30% | 69.1% | 0 / 3,172 | 100.00% | 0.00% to 0.00% | 876 / 1,421 |
| Bank fee inside the payment | 5% | 75.8% | 0 / 3,480 | 100.00% | 0.00% to 0.00% | 683 / 1,113 |
| Bank fee inside the payment | 15% | 67.7% | 0 / 3,109 | 100.00% | 0.00% to 0.00% | 735 / 1,484 |
| Bank fee inside the payment | 30% | 55.3% | 0 / 2,538 | 100.00% | 0.00% to 0.00% | 864 / 2,055 |
| Payment split in 2 or 3 | 5% | 78.5% | 0 / 3,772 | 100.00% | 0.00% to 0.00% | 730 / 1,034 |
| Payment split in 2 or 3 | 15% | 75.8% | 1 / 4,005 | 99.98% | 0.00% to 0.08% | 901 / 1,279 |
| Payment split in 2 or 3 | 30% | 71.6% | 0 / 4,293 | 100.00% | 0.00% to 0.00% | 1,245 / 1,702 |
| Two payments merged | 5% | 79.0% | 0 / 3,553 | 100.00% | 0.00% to 0.00% | 674 / 945 |
| Two payments merged | 15% | 78.1% | 1 / 3,397 | 99.97% | 0.00% to 0.09% | 682 / 954 |
| Two payments merged | 30% | 76.0% | 0 / 3,162 | 100.00% | 0.00% to 0.00% | 708 / 1,000 |
| Bill paid twice | 5% | 76.7% | 4 / 3,527 | 99.89% | 0.03% to 0.22% | 793 / 1,070 |
| Bill paid twice | 15% | 71.0% | 19 / 3,281 | 99.42% | 0.30% to 0.91% | 1,054 / 1,331 |
| Bill paid twice | 30% | 61.8% | 37 / 2,874 | 98.71% | 0.94% to 1.65% | 1,478 / 1,756 |
| Paid 45 to 150 days later | 5% | 77.8% | 0 / 3,575 | 100.00% | 0.00% to 0.00% | 675 / 1,018 |
| Paid 45 to 150 days later | 15% | 73.3% | 0 / 3,365 | 100.00% | 0.00% to 0.00% | 749 / 1,228 |
| Paid 45 to 150 days later | 30% | 67.2% | 0 / 3,088 | 100.00% | 0.00% to 0.00% | 785 / 1,505 |
| Wrong AmountDue | 5% | 76.9% | 9 / 3,533 | 99.75% | 0.11% to 0.40% | 642 / 1,060 |
| Wrong AmountDue | 15% | 72.2% | 29 / 3,315 | 99.13% | 0.55% to 1.22% | 594 / 1,278 |
| Wrong AmountDue | 30% | 64.9% | 56 / 2,981 | 98.12% | 1.40% to 2.39% | 564 / 1,612 |
| Bill entered twice | 5% | 76.8% | 0 / 3,528 | 100.00% | 0.00% to 0.00% | 672 / 1,065 |
| Bill entered twice | 15% | 70.7% | 0 / 3,246 | 100.00% | 0.00% to 0.00% | 714 / 1,347 |
| Bill entered twice | 30% | 62.9% | 0 / 2,890 | 100.00% | 0.00% to 0.00% | 715 / 1,703 |
| Same-amount bill next month, unpaid | 5% | 77.9% | 0 / 3,579 | 100.00% | 0.00% to 0.00% | 737 / 1,014 |
| Same-amount bill next month, unpaid | 15% | 74.8% | 0 / 3,435 | 100.00% | 0.00% to 0.00% | 882 / 1,158 |
| Same-amount bill next month, unpaid | 30% | 70.0% | 0 / 3,214 | 100.00% | 0.00% to 0.00% | 1,098 / 1,379 |
| Bill never entered | 5% | 79.3% | 37 / 3,532 | 98.95% | 0.74% to 1.35% | 611 / 913 |
| Bill never entered | 15% | 78.1% | 68 / 3,237 | 97.90% | 1.69% to 2.55% | 552 / 891 |
| Bill never entered | 30% | 76.6% | 140 / 2,824 | 95.04% | 3.94% to 6.11% | 486 / 822 |
| Never entered, but next month's twin was | 5% | 79.4% | 63 / 3,553 | 98.23% | 1.34% to 2.24% | 636 / 909 |
| Never entered, but next month's twin was | 15% | 78.7% | 175 / 3,353 | 94.78% | 4.43% to 5.97% | 581 / 872 |
| Never entered, but next month's twin was | 30% | 76.7% | 337 / 2,952 | 88.58% | 10.52% to 12.39% | 542 / 817 |
| Bill amount keyed wrong | 5% | 76.4% | 11 / 3,510 | 99.69% | 0.14% to 0.49% | 679 / 1,083 |
| Bill amount keyed wrong | 15% | 69.6% | 37 / 3,196 | 98.84% | 0.77% to 1.60% | 734 / 1,397 |
| Bill amount keyed wrong | 30% | 59.5% | 47 / 2,731 | 98.28% | 1.27% to 2.19% | 873 / 1,862 |
| CIS rate not recorded | 5% | 79.1% | 1 / 3,633 | 99.97% | 0.00% to 0.08% | 668 / 960 |
| CIS rate not recorded | 15% | 77.6% | 10 / 3,562 | 99.72% | 0.11% to 0.46% | 700 / 1,031 |
| CIS rate not recorded | 30% | 75.0% | 8 / 3,447 | 99.77% | 0.09% to 0.39% | 779 / 1,146 |
| All suppliers renamed | 100% | 69.0% | 0 / 3,170 | 100.00% | 0.00% to 0.00% | 919 / 1,423 |
| All fifteen at once | 1% | 74.2% | 20 / 3,383 | 99.41% | 0.35% to 0.87% | 741 / 1,170 |
| All fifteen at once | 2% | 69.8% | 48 / 3,185 | 98.49% | 1.10% to 1.99% | 812 / 1,366 |
| All fifteen at once | 5% | 56.1% | 92 / 2,512 | 96.34% | 2.98% to 4.33% | 949 / 1,927 |

### Clean set

| Damage | Rows hit | Auto-match rate | Wrong / auto-matched lines | Accuracy | Error rate, 95% interval | Not matched, but right answer queued |
|---|---|---|---|---|---|---|
| No added damage | 0% | 92.2% | 0 / 4,319 | 100.00% | 0.00% to 0.00% | 363 / 365 |
| No reference on the payment | 5% | 92.1% | 0 / 4,312 | 100.00% | 0.00% to 0.00% | 370 / 372 |
| No reference on the payment | 15% | 91.7% | 0 / 4,296 | 100.00% | 0.00% to 0.00% | 384 / 388 |
| No reference on the payment | 30% | 90.9% | 0 / 4,258 | 100.00% | 0.00% to 0.00% | 421 / 426 |
| Two digits swapped in the reference | 5% | 88.9% | 0 / 4,163 | 100.00% | 0.00% to 0.00% | 511 / 521 |
| Two digits swapped in the reference | 15% | 82.6% | 0 / 3,869 | 100.00% | 0.00% to 0.00% | 803 / 815 |
| Two digits swapped in the reference | 30% | 73.9% | 0 / 3,462 | 100.00% | 0.00% to 0.00% | 1,163 / 1,222 |
| Payee is an unknown trading name | 5% | 90.4% | 0 / 4,235 | 100.00% | 0.00% to 0.00% | 405 / 449 |
| Payee is an unknown trading name | 15% | 87.2% | 0 / 4,086 | 100.00% | 0.00% to 0.00% | 477 / 598 |
| Payee is an unknown trading name | 30% | 81.7% | 0 / 3,826 | 100.00% | 0.00% to 0.00% | 622 / 858 |
| Bank fee inside the payment | 5% | 86.8% | 0 / 4,064 | 100.00% | 0.00% to 0.00% | 477 / 620 |
| Bank fee inside the payment | 15% | 77.1% | 0 / 3,610 | 100.00% | 0.00% to 0.00% | 642 / 1,074 |
| Bank fee inside the payment | 30% | 63.2% | 0 / 2,961 | 100.00% | 0.00% to 0.00% | 872 / 1,723 |
| Payment split in 2 or 3 | 5% | 90.0% | 0 / 4,410 | 100.00% | 0.00% to 0.00% | 448 / 491 |
| Payment split in 2 or 3 | 15% | 86.8% | 0 / 4,702 | 100.00% | 0.00% to 0.00% | 576 / 712 |
| Payment split in 2 or 3 | 30% | 82.2% | 0 / 5,012 | 100.00% | 0.00% to 0.00% | 761 / 1,083 |
| Two payments merged | 5% | 91.6% | 0 / 4,205 | 100.00% | 0.00% to 0.00% | 379 / 388 |
| Two payments merged | 15% | 90.0% | 0 / 3,997 | 100.00% | 0.00% to 0.00% | 416 / 443 |
| Two payments merged | 30% | 88.8% | 0 / 3,773 | 100.00% | 0.00% to 0.00% | 424 / 475 |
| Bill paid twice | 5% | 88.7% | 0 / 4,156 | 100.00% | 0.00% to 0.00% | 526 / 528 |
| Bill paid twice | 15% | 81.7% | 0 / 3,828 | 100.00% | 0.00% to 0.00% | 848 / 856 |
| Bill paid twice | 30% | 71.8% | 0 / 3,363 | 100.00% | 0.00% to 0.00% | 1,313 / 1,321 |
| Paid 45 to 150 days later | 5% | 90.3% | 0 / 4,230 | 100.00% | 0.00% to 0.00% | 393 / 454 |
| Paid 45 to 150 days later | 15% | 85.7% | 1 / 4,012 | 99.98% | 0.00% to 0.07% | 493 / 672 |
| Paid 45 to 150 days later | 30% | 80.3% | 0 / 3,761 | 100.00% | 0.00% to 0.00% | 572 / 923 |
| Wrong AmountDue | 5% | 87.9% | 0 / 4,118 | 100.00% | 0.00% to 0.00% | 376 / 566 |
| Wrong AmountDue | 15% | 80.7% | 0 / 3,779 | 100.00% | 0.00% to 0.00% | 398 / 905 |
| Wrong AmountDue | 30% | 70.5% | 1 / 3,304 | 99.97% | 0.00% to 0.09% | 411 / 1,380 |
| Bill entered twice | 5% | 88.1% | 0 / 4,126 | 100.00% | 0.00% to 0.00% | 433 / 558 |
| Bill entered twice | 15% | 80.4% | 0 / 3,765 | 100.00% | 0.00% to 0.00% | 553 / 919 |
| Bill entered twice | 30% | 71.0% | 0 / 3,326 | 100.00% | 0.00% to 0.00% | 654 / 1,358 |
| Same-amount bill next month, unpaid | 5% | 89.9% | 0 / 4,209 | 100.00% | 0.00% to 0.00% | 463 / 475 |
| Same-amount bill next month, unpaid | 15% | 86.0% | 0 / 4,026 | 100.00% | 0.00% to 0.00% | 631 / 658 |
| Same-amount bill next month, unpaid | 30% | 81.4% | 0 / 3,814 | 100.00% | 0.00% to 0.00% | 827 / 870 |
| Bill never entered | 5% | 89.6% | 0 / 4,028 | 100.00% | 0.00% to 0.00% | 362 / 468 |
| Bill never entered | 15% | 86.4% | 0 / 3,585 | 100.00% | 0.00% to 0.00% | 353 / 565 |
| Bill never entered | 30% | 82.9% | 3 / 2,957 | 99.90% | 0.00% to 0.27% | 346 / 612 |
| Never entered, but next month's twin was | 5% | 91.2% | 82 / 4,142 | 98.02% | 1.50% to 2.51% | 360 / 395 |
| Never entered, but next month's twin was | 15% | 90.0% | 213 / 3,827 | 94.43% | 4.82% to 6.36% | 353 / 418 |
| Never entered, but next month's twin was | 30% | 88.1% | 396 / 3,316 | 88.06% | 10.95% to 13.10% | 349 / 421 |
| Bill amount keyed wrong | 5% | 87.1% | 0 / 4,082 | 100.00% | 0.00% to 0.00% | 440 / 602 |
| Bill amount keyed wrong | 15% | 76.7% | 2 / 3,594 | 99.94% | 0.00% to 0.14% | 626 / 1,090 |
| Bill amount keyed wrong | 30% | 63.1% | 3 / 2,957 | 99.90% | 0.00% to 0.21% | 918 / 1,727 |
| CIS rate not recorded | 5% | 90.3% | 0 / 4,230 | 100.00% | 0.00% to 0.00% | 436 / 454 |
| CIS rate not recorded | 15% | 88.0% | 0 / 4,124 | 100.00% | 0.00% to 0.00% | 527 / 560 |
| CIS rate not recorded | 30% | 84.7% | 0 / 3,966 | 100.00% | 0.00% to 0.00% | 662 / 718 |
| All suppliers renamed | 100% | 85.2% | 0 / 3,993 | 100.00% | 0.00% to 0.00% | 519 / 691 |
| All fifteen at once | 1% | 84.5% | 20 / 3,932 | 99.49% | 0.33% to 0.73% | 521 / 718 |
| All fifteen at once | 2% | 78.3% | 21 / 3,609 | 99.42% | 0.34% to 0.87% | 640 / 999 |
| All fifteen at once | 5% | 61.3% | 58 / 2,767 | 97.90% | 1.54% to 2.68% | 889 / 1,729 |

## Why matches go wrong

One pattern explains most of it: **the right bill is not available, and another bill of the same supplier for the same money is.** The matcher then sees one perfect candidate and no rival.

- The right bill was never entered. The worst case is a supplier who charges the same amount every month: this month's bill is missing, next month's is there.
- The right bill is there, but its amount, CIS rate or AmountDue is wrong, so its usual payment is ruled out.
- The bill was already paid, and the second payment looks like it pays the twin.

If both bills are in the ledger and correct, the same twins cause no errors: they tie, and a person decides ("Same-amount bill next month, unpaid", 0 wrong).

Two limits of the study:

- In the stress set, a twin's number is the original number plus a 9, so the original looks like the twin with a digit missing. In the first run this may have helped 45 of 170 wrong lines (never entered, twin was, 15%). Real invoice numbers would do this less often.
- Whoever chose the damage (Claude) also wrote the matcher. The study breaks the assumptions listed in D-021, not ones nobody has thought of.

## First run: original matcher (commit 6711361), seeds 900 to 919

Kept because it was planned first. Its wrong lines led to fix 2 in D-022, so these seeds are not a fair test of the final matcher. Stress set:

| Damage | Rows hit | Auto-match rate | Wrong / auto-matched lines | Accuracy | Error rate, 95% interval | Not matched, but right answer queued |
|---|---|---|---|---|---|---|
| No added damage | 0% | 79.8% | 0 / 3,750 | 100.00% | 0.00% to 0.00% | 672 / 950 |
| No reference on the payment | 5% | 79.3% | 0 / 3,729 | 100.00% | 0.00% to 0.00% | 688 / 971 |
| No reference on the payment | 15% | 78.2% | 0 / 3,675 | 100.00% | 0.00% to 0.00% | 717 / 1,025 |
| No reference on the payment | 30% | 76.6% | 0 / 3,598 | 100.00% | 0.00% to 0.00% | 762 / 1,102 |
| Two digits swapped in the reference | 5% | 78.0% | 0 / 3,666 | 100.00% | 0.00% to 0.00% | 735 / 1,034 |
| Two digits swapped in the reference | 15% | 74.1% | 0 / 3,485 | 100.00% | 0.00% to 0.00% | 878 / 1,215 |
| Two digits swapped in the reference | 30% | 68.6% | 0 / 3,224 | 100.00% | 0.00% to 0.00% | 1,108 / 1,476 |
| Payee is an unknown trading name | 5% | 78.3% | 0 / 3,679 | 100.00% | 0.00% to 0.00% | 701 / 1,021 |
| Payee is an unknown trading name | 15% | 74.7% | 0 / 3,512 | 100.00% | 0.00% to 0.00% | 766 / 1,188 |
| Payee is an unknown trading name | 30% | 69.7% | 1 / 3,278 | 99.97% | 0.00% to 0.09% | 879 / 1,423 |
| Bank fee inside the payment | 5% | 76.1% | 1 / 3,580 | 99.97% | 0.00% to 0.08% | 702 / 1,121 |
| Bank fee inside the payment | 15% | 68.0% | 0 / 3,197 | 100.00% | 0.00% to 0.00% | 782 / 1,503 |
| Bank fee inside the payment | 30% | 54.6% | 1 / 2,569 | 99.96% | 0.00% to 0.12% | 897 / 2,132 |
| Payment split in 2 or 3 | 5% | 78.5% | 0 / 3,863 | 100.00% | 0.00% to 0.00% | 738 / 1,055 |
| Payment split in 2 or 3 | 15% | 75.3% | 0 / 4,061 | 100.00% | 0.00% to 0.00% | 952 / 1,331 |
| Payment split in 2 or 3 | 30% | 72.6% | 1 / 4,433 | 99.98% | 0.00% to 0.07% | 1,225 / 1,675 |
| Two payments merged | 5% | 79.0% | 0 / 3,633 | 100.00% | 0.00% to 0.00% | 688 / 967 |
| Two payments merged | 15% | 77.6% | 1 / 3,440 | 99.97% | 0.00% to 0.09% | 719 / 995 |
| Two payments merged | 30% | 75.5% | 0 / 3,196 | 100.00% | 0.00% to 0.00% | 743 / 1,035 |
| Bill paid twice | 5% | 76.7% | 4 / 3,608 | 99.89% | 0.03% to 0.22% | 817 / 1,096 |
| Bill paid twice | 15% | 70.9% | 19 / 3,352 | 99.43% | 0.39% to 0.76% | 1,085 / 1,367 |
| Bill paid twice | 30% | 61.3% | 36 / 2,919 | 98.77% | 0.84% to 1.63% | 1,535 / 1,817 |
| Paid 45 to 150 days later | 5% | 77.4% | 0 / 3,638 | 100.00% | 0.00% to 0.00% | 708 / 1,062 |
| Paid 45 to 150 days later | 15% | 73.7% | 1 / 3,466 | 99.97% | 0.00% to 0.09% | 751 / 1,235 |
| Paid 45 to 150 days later | 30% | 67.5% | 4 / 3,177 | 99.87% | 0.00% to 0.29% | 814 / 1,526 |
| Wrong AmountDue | 5% | 77.8% | 19 / 3,656 | 99.48% | 0.30% to 0.76% | 638 / 1,044 |
| Wrong AmountDue | 15% | 73.6% | 57 / 3,459 | 98.35% | 1.24% to 2.04% | 611 / 1,241 |
| Wrong AmountDue | 30% | 65.9% | 73 / 3,096 | 97.64% | 1.80% to 2.98% | 535 / 1,604 |
| Bill entered twice | 5% | 76.7% | 0 / 3,607 | 100.00% | 0.00% to 0.00% | 688 / 1,093 |
| Bill entered twice | 15% | 71.3% | 0 / 3,350 | 100.00% | 0.00% to 0.00% | 698 / 1,350 |
| Bill entered twice | 30% | 62.4% | 0 / 2,935 | 100.00% | 0.00% to 0.00% | 741 / 1,765 |
| Same-amount bill next month, unpaid | 5% | 78.0% | 0 / 3,665 | 100.00% | 0.00% to 0.00% | 753 / 1,035 |
| Same-amount bill next month, unpaid | 15% | 74.8% | 0 / 3,516 | 100.00% | 0.00% to 0.00% | 902 / 1,184 |
| Same-amount bill next month, unpaid | 30% | 70.1% | 0 / 3,295 | 100.00% | 0.00% to 0.00% | 1,117 / 1,405 |
| Bill never entered | 5% | 79.5% | 33 / 3,621 | 99.09% | 0.61% to 1.23% | 613 / 925 |
| Bill never entered | 15% | 78.6% | 87 / 3,324 | 97.38% | 2.10% to 3.19% | 547 / 882 |
| Bill never entered | 30% | 76.4% | 115 / 2,858 | 95.98% | 3.29% to 4.80% | 490 / 850 |
| Never entered, but next month's twin was | 5% | 79.4% | 71 / 3,638 | 98.05% | 1.55% to 2.42% | 647 / 930 |
| Never entered, but next month's twin was | 15% | 78.3% | 170 / 3,336 | 94.90% | 4.55% to 5.63% | 606 / 890 |
| Never entered, but next month's twin was | 30% | 76.4% | 318 / 2,956 | 89.24% | 9.86% to 11.59% | 551 / 835 |
| Bill amount keyed wrong | 5% | 76.6% | 18 / 3,598 | 99.50% | 0.28% to 0.74% | 704 / 1,102 |
| Bill amount keyed wrong | 15% | 71.1% | 58 / 3,343 | 98.27% | 1.29% to 2.20% | 742 / 1,357 |
| Bill amount keyed wrong | 30% | 60.4% | 83 / 2,838 | 97.08% | 2.25% to 3.62% | 878 / 1,862 |
| CIS rate not recorded | 5% | 79.1% | 8 / 3,716 | 99.78% | 0.05% to 0.41% | 692 / 984 |
| CIS rate not recorded | 15% | 77.5% | 16 / 3,642 | 99.56% | 0.22% to 0.69% | 734 / 1,058 |
| CIS rate not recorded | 30% | 75.2% | 23 / 3,535 | 99.35% | 0.39% to 0.92% | 794 / 1,165 |
| All suppliers renamed | 100% | 68.9% | 0 / 3,239 | 100.00% | 0.00% to 0.00% | 963 / 1,461 |
| All fifteen at once | 1% | 74.3% | 30 / 3,474 | 99.14% | 0.55% to 1.21% | 757 / 1,195 |
| All fifteen at once | 2% | 70.2% | 56 / 3,265 | 98.28% | 1.24% to 2.19% | 806 / 1,373 |
| All fifteen at once | 5% | 55.7% | 115 / 2,538 | 95.47% | 3.74% to 5.36% | 1,003 / 1,962 |

## Reproduce

Each run takes several minutes. The CSV goes to `data/synthetic/`, which is not in git: the pre-commit hook allows no data files in a commit.

```powershell
uv run python scripts/robustness.py run --seeds $(960..979) --out data/synthetic/robustness_960_final.csv
uv run python scripts/robustness.py show data/synthetic/robustness_960_final.csv
uv run python scripts/robustness.py plot data/synthetic/robustness_960_final.csv
uv run python scripts/robustness.py options --seeds $(960..979)      # the open choices in D-023
```
