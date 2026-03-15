import pandas as pd
import numpy as np
import os
import logging
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.metrics import accuracy_score
from xgboost import XGBClassifier

# --- 1. SETUP PATHS & LOGGING (Exactly as your original) ---
base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) 

#
raw_dir = os.path.join(base_dir, 'data', 'raw')
os.makedirs(raw_dir, exist_ok = True)
raw_path = os.path.join(raw_dir, "diabetes_130_raw.csv")

#
processed_dir = os.path.join(base_dir, 'data', 'processed')
os.makedirs(processed_dir, exist_ok = True)
processed_path = os.path.join(processed_dir, "one_hot_processed_diabetes_130.csv")

#
log_dir = os.path.join(base_dir, "logs")
os.makedirs(log_dir, exist_ok = True)
log_file = os.path.join(log_dir, "one_hot_pipeline.log")

logging.basicConfig(
    filename=log_file,
    level=logging.INFO,
    format="%(asctime)s : %(levelname)s : %(message)s"
)

# --- 2. DATA LOADING & CLEANING (Your logic) ---
def load_data(path): 
    try:
        df = pd.read_csv(path)
        logging.info("Data loaded successfully")
        return df
    except Exception as e:
        logging.error(f"Error loading data: {e}")
        raise

def clean_data(df):
    df.replace("?", np.nan, inplace=True)
    # Using ffill() as you did, then a constant for remaining NaNs
    df = df.ffill()
    df = df.fillna("Unknown")
    logging.info("Data Cleaned")
    return df

# --- 3. THE PIPELINE BUILDER (The New Piece) ---
def get_preprocessing_pipeline(X):
    """
    Creates a ColumnTransformer that handles Numeric and Categorical data separately.
    """
    cat_cols = X.select_dtypes(include=['object', 'category']).columns
    num_cols = X.select_dtypes(include=['int64', 'float64']).columns

    # Numerical: Fill missing with median, then Scale
    num_transformer = Pipeline(steps=[
        ('imputer', SimpleImputer(strategy='median')),
        ('scaler', StandardScaler())
    ])

    # Categorical: One-Hot Encode (Handles unseen labels automatically)
    cat_transformer = Pipeline(steps=[
        ('encoder', OneHotEncoder(handle_unknown='ignore', sparse_output=False))
    ])

    # Combine them
    preprocessor = ColumnTransformer(
        transformers=[
            ('num', num_transformer, num_cols),
            ('cat', cat_transformer, cat_cols)
        ]
    )
    return preprocessor

# --- 4. MAIN EXECUTION ---
def main():
    logging.info("Healthcare pipeline started")

    # Load and Clean
    df = load_data(raw_path)
    df = clean_data(df)

    # Target Engineering
    df['readmitted'] = df['readmitted'].apply(lambda x: 1 if x == '<30' else 0)

    # Train/Test Split BEFORE processing (The Leakage Prevention)
    X = df.drop("readmitted", axis=1)
    y = df["readmitted"]
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42
    )
    logging.info(f"Data split: Train={X_train.shape}, Test={X_test.shape}")

    # Build the Full Pipeline
    preprocessor = get_preprocessing_pipeline(X_train)
    
    full_pipeline = Pipeline(steps=[
        ('preprocessor', preprocessor),
        ('classifier', XGBClassifier(eval_metric='logloss'))
    ])

    # TRAIN
    logging.info("Starting model training...")
    full_pipeline.fit(X_train, y_train) 
    # ^ This fits the scaler/encoder on TRAIN only.

    # EVALUATE
    preds = full_pipeline.predict(X_test)
    # ^ This uses the TRAIN scales/encodings to transform TEST.
    
    acc = accuracy_score(y_test, preds)
    logging.info(f"XGB Pipeline Accuracy: {acc}")
    print(f"Pipeline Training Complete. Accuracy: {acc}")

if __name__ == "__main__":
    main()