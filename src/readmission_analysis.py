import pandas as pd
import numpy as np
import os
import logging

from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline

from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    roc_auc_score
)

from sklearn.linear_model import LogisticRegression
from xgboost import XGBClassifier

# ------------------ PATHS & LOGGING ------------------
base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

raw_path = os.path.join(base_dir, "data", "raw", "diabetes_130_raw.csv")

processed_dir = os.path.join(base_dir, "data", "processed")
os.makedirs(processed_dir, exist_ok=True)

log_file = os.path.join(base_dir, "logs", "pipeline.log")
os.makedirs(os.path.dirname(log_file), exist_ok=True)

logging.basicConfig(
    filename=log_file,
    level=logging.INFO,
    format="%(asctime)s : %(levelname)s : %(message)s"
)

# ------------------ LOAD DATA ------------------
def load_data(path):
    df = pd.read_csv(path)
    logging.info("Data loaded successfully")
    return df

# ------------------ CLEAN DATA ------------------
def clean_data(df):
    df = df.copy()
    df.replace("?", np.nan, inplace=True)
    return df  # Let pipeline handle imputation

# ------------------ PREPROCESSING ------------------
def get_preprocessing_pipeline(X):
    cat_cols = X.select_dtypes(include=['object', 'category']).columns
    num_cols = X.select_dtypes(include=['int64', 'float64']).columns

    num_pipeline = Pipeline([
        ('imputer', SimpleImputer(strategy='median')),
        ('scaler', StandardScaler())
    ])

    cat_pipeline = Pipeline([
        ('imputer', SimpleImputer(strategy='constant', fill_value='Unknown')),
        ('encoder', OneHotEncoder(handle_unknown='ignore', sparse_output=False))
    ])

    preprocessor = ColumnTransformer([
        ('num', num_pipeline, num_cols),
        ('cat', cat_pipeline, cat_cols)
    ])

    return preprocessor

# ------------------ SAVE PROCESSED DATA ------------------
def save_processed_data(preprocessor, X_train, X_test, y_train, y_test, base_dir):

    processed_dir = os.path.join(base_dir, "data", "processed")
    os.makedirs(processed_dir, exist_ok=True)

    # Transform using TRAIN-FITTED preprocessor
    X_train_processed = preprocessor.transform(X_train)
    X_test_processed = preprocessor.transform(X_test)

    # Convert to DataFrame
    X_train_df = pd.DataFrame(X_train_processed)
    X_test_df = pd.DataFrame(X_test_processed)

    # Add target
    X_train_df["target"] = y_train.reset_index(drop=True)
    X_test_df["target"] = y_test.reset_index(drop=True)

    # Save
    X_train_df.to_csv(os.path.join(processed_dir, "train_processed.csv"), index=False)
    X_test_df.to_csv(os.path.join(processed_dir, "test_processed.csv"), index=False)

    logging.info("Processed train/test data saved successfully")

# ------------------ EVALUATION ------------------
def evaluate_model(model, X_test, y_test):
    preds = model.predict(X_test)
    probs = model.predict_proba(X_test)[:, 1]

    acc = accuracy_score(y_test, preds)
    precision = precision_score(y_test, preds)
    recall = recall_score(y_test, preds)
    roc_auc = roc_auc_score(y_test, probs)

    return acc, precision, recall, roc_auc

# ------------------ MAIN ------------------
def main():
    logging.info("Pipeline started")

    df = load_data(raw_path)
    df = clean_data(df)

    # Target encoding
    df['readmitted'] = df['readmitted'].apply(lambda x: 1 if x == '<30' else 0)

    X = df.drop("readmitted", axis=1)
    y = df["readmitted"]

    # SPLIT (leakage prevention step 1)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42
    )

    preprocessor = get_preprocessing_pipeline(X_train)

    models = {
        "Logistic Regression": LogisticRegression(max_iter=1000),
        "XGBoost": XGBClassifier(eval_metric='logloss')
    }

    for name, model in models.items():

        pipeline = Pipeline([
            ('preprocessor', preprocessor),
            ('model', model)
        ])

        logging.info(f"Training {name}")
        pipeline.fit(X_train, y_train)  # leakage prevention step 2

        # SAVE PROCESSED DATA (after fitting)
        preprocessor_fitted = pipeline.named_steps['preprocessor']

        save_processed_data(
            preprocessor_fitted,
            X_train,
            X_test,
            y_train,
            y_test,
            base_dir
        )

        # Evaluate
        acc, precision, recall, roc_auc = evaluate_model(pipeline, X_test, y_test)

        print(f"\n{name} Results:")
        print(f"Accuracy: {acc:.4f}")
        print(f"Precision: {precision:.4f}")
        print(f"Recall: {recall:.4f}")
        print(f"ROC-AUC: {roc_auc:.4f}")

        logging.info(f"{name} -> Acc:{acc}, Prec:{precision}, Recall:{recall}, AUC:{roc_auc}")

if __name__ == "__main__":
    main()