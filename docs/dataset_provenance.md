# Dataset provenance and attribution

## Primary source

The project uses the **Diabetes 130-US Hospitals for Years 1999-2008** dataset
from the UCI Machine Learning Repository:

- Dataset page: https://archive.ics.uci.edu/dataset/296/diabetes+130-us+hospitals+for+years+1999-2008
- DOI: https://doi.org/10.24432/C5230J
- Dataset citation: Clore, J., Cios, K., DeShazo, J., & Strack, B. (2014).
  *Diabetes 130-US Hospitals for Years 1999-2008* [Dataset]. UCI Machine
  Learning Repository.
- License listed by UCI: Creative Commons Attribution 4.0 International
  (CC BY 4.0). Retain this attribution and the license notice when redistributing
  or adapting the dataset.

The dataset contains 101,766 hospital encounters and covers care at 130 US
hospitals/integrated delivery networks during 1999-2008. The repository's CSV
has 50 columns: source features, the two identifiers and the outcome label.
UCI describes the dataset as containing demographic information, including
age, gender and race. Handle the file as sensitive research data and do not
upload real patient records or protected health information to this prototype.

## Associated publication

Strack, B., DeShazo, J. P., Gennings, C., Olmo, J. L., Ventura, S.,
Cios, K. J., & Clore, J. N. (2014). Impact of HbA1c Measurement on Hospital
Readmission Rates: Analysis of 70,000 Clinical Database Patient Records.
*BioMed Research International*, 2014, Article 781670.
https://doi.org/10.1155/2014/781670

## Project-specific handling

- The repository file is `data/raw/diabetes_130_raw.csv`.
- The source label mapping is documented in [the data contract](data_contract.md).
- The validation report records the local file's SHA-256 checksum so later
  runs can be compared with the exact version used for analysis.
- Do not claim the local file is byte-for-byte identical to a fresh UCI download
  unless its checksum is compared with that download.
- The source does not provide exact subsequent encounter timestamps in this
  project file. The project therefore reports the label as dataset-defined
  early readmission and does not claim independent verification of the
  30-day outcome.
