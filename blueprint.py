import time
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from notebookutils import mssparkutils
import sempy_labs as labs

# -----------------------------------
# Step 0: Read CSV Files
# -----------------------------------
def read_csv_files():
    """Read Adobe Analytics and Qualtrics CSV files"""
    try:
        # Read the CSV files from lakehouse Files folder
        adobe_df = pd.read_csv('/lakehouse/default/Files/adobe_analytics.csv')
        qualtrics_df = pd.read_csv('/lakehouse/default/Files/qualtrics.csv')
        
        print("✅ Adobe Analytics data loaded:")
        print(f"   - Shape: {adobe_df.shape}")
        print(f"   - Columns: {list(adobe_df.columns)}")
        print(adobe_df.head(3))
        
        print("\n✅ Qualtrics Survey data loaded:")
        print(f"   - Shape: {qualtrics_df.shape}")
        print(f"   - Columns: {list(qualtrics_df.columns)}")
        print(qualtrics_df.head(3))
        
        return adobe_df, qualtrics_df
        
    except FileNotFoundError as e:
        print(f"❌ CSV file not found: {e}")
        print("📝 Please ensure your CSV files are uploaded to the lakehouse Files section")
        print("   Expected files: 'adobe_analytics.csv' and 'qualtrics.csv'")
        return None, None
    except Exception as e:
        print(f"❌ Error reading CSV files: {e}")
        return None, None

def create_joined_dataset(adobe_df, qualtrics_df):
    """Join Adobe and Qualtrics data for analysis"""
    # Join on customer_id
    joined_df = adobe_df.merge(
        qualtrics_df, 
        on='customer_id', 
        how='left',
        suffixes=('_adobe', '_qualtrics')
    )
    
    # Create derived columns for analysis
    joined_df['price_gap_rush'] = joined_df['abandoned_price'] - joined_df['max_willingness_pay_rush']
    joined_df['price_gap_nonrush'] = joined_df['abandoned_price'] - joined_df['max_willingness_pay_nonrush']
    
    # Create customer segments
    joined_df['customer_segment'] = joined_df.apply(
        lambda row: 'High_Val_High_Freq' if row['total_customer_lifetime_value'] >= 5000 and row['booking_frequency_12months'] > 6
        else 'High_Val_Low_Freq' if row['total_customer_lifetime_value'] >= 5000 and row['booking_frequency_12months'] <= 2
        else 'Low_Val_High_Freq' if row['total_customer_lifetime_value'] < 5000 and row['booking_frequency_12months'] > 6
        else 'Low_Val_Low_Freq',
        axis=1
    )
    
    # Create appropriate price gap based on season
    joined_df['price_gap'] = np.where(
        joined_df['season_type'] == 'Rush',
        joined_df['price_gap_rush'],
        joined_df['price_gap_nonrush']
    )
    
    # Create recommended coupon amount (e.g., 70% of price gap)
    joined_df['recommended_coupon'] = np.maximum(0, joined_df['price_gap'] * 0.7)
    
    print("✅ Joined dataset created:")
    print(f"   - Shape: {joined_df.shape}")
    print(f"   - New columns added: customer_segment, price_gap, recommended_coupon")
    print("\n📊 Sample of joined data:")
    print(joined_df[['customer_id', 'abandoned_price', 'season_type', 'customer_segment', 'price_gap', 'recommended_coupon']].head())
    
    return joined_df

# -----------------------------------
# Helper function to create Direct Lake Semantic Model
# -----------------------------------
def create_semantic_model_from_lakehouse(lakehouse_name, lakehouse_id, table_name, semantic_model_name=None):
    """
    Creates a Direct Lake semantic model from a Fabric lakehouse table.
    
    Parameters:
    - lakehouse_name: Name of the lakehouse
    - lakehouse_id: ID of the lakehouse
    - table_name: Name of the table in the lakehouse
    - semantic_model_name: Optional custom name for semantic model (defaults to lakehouse_name + "_SemanticModel")
    
    Returns:
    - semantic_model_id if successful, None if failed
    """
    print("📊 Creating Direct Lake semantic model...")
    
    try:
        # Wait for lakehouse to be fully ready
        print("⏳ Waiting for lakehouse to be ready...")
        
        # Set semantic model name
        if not semantic_model_name:
            semantic_model_name = f"{lakehouse_name}_SemanticModel"
        
        # Method 1: Try to use directlake functionality 
        try:
            import sempy_labs.directlake as directlake
            
            # Use the correct function with required lakehouse_tables parameter
            directlake.generate_direct_lake_semantic_model(
                dataset=semantic_model_name,
                lakehouse=lakehouse_name,
                lakehouse_tables=[table_name],  # Required parameter: list of tables
                overwrite=True
            )
            print(f"✅ Direct Lake semantic model created: {semantic_model_name}")
            
        except Exception as e:
            # Fallback method: Create blank semantic model and add Direct Lake tables
            print(f"📝 Using fallback method - Primary method failed: {e}")
            print("Creating blank semantic model...")
            
            try:
                # Create blank semantic model
                labs.create_blank_semantic_model(
                    dataset=semantic_model_name,
                    overwrite=True
                )
                
                # Add the table from lakehouse using Direct Lake with correct parameter name
                import sempy_labs.directlake as directlake
                
                directlake.add_table_to_direct_lake_semantic_model(
                    dataset=semantic_model_name,
                    lakehouse=lakehouse_name,
                    table_name=table_name  # Correct parameter name is table_name, not lakehouse_table_name
                )
                
                print(f"✅ Semantic model created and table added: {semantic_model_name}")
                
            except Exception as fallback_error:
                print(f"⚠️ Error in fallback method: {fallback_error}")
                print("💡 The semantic model was created but table connection may need manual setup")
                # Don't raise the error, semantic model is already created
        
        # Verify semantic model was created
        datasets = labs.list_datasets()
        model_match = datasets[datasets["Dataset Name"] == semantic_model_name]
        
        if not model_match.empty:
            dataset_id = model_match.iloc[0]["Dataset ID"]
            print(f"✅ Semantic model verified: {semantic_model_name} (ID: {dataset_id})")
            print("📊 You can now create Power BI reports using this semantic model!")
            
            # Provide next steps guidance
            print(f"""
📋 Next Steps:
1. Go to Fabric Portal → Your Workspace
2. Click 'New' → 'Power BI Report'
3. Select semantic model: '{semantic_model_name}'
4. Start building visuals with your '{table_name}' table
            """)
            
            return dataset_id
        else:
            print("⚠️ Semantic model creation may still be in progress. Check your workspace in a few minutes.")
            return None
            
    except Exception as e:
        print(f"⚠️ Error creating semantic model: {e}")
        print("💡 Alternative: Create semantic model manually from the lakehouse in Fabric Portal")
        return None

# -----------------------------------
# Complete Airline Fabric Pipeline Class
# -----------------------------------
class AirlineAnalyticsPipeline:
    def __init__(self, adobe_df, qualtrics_df):
        self.adobe_df = adobe_df
        self.qualtrics_df = qualtrics_df
        self.joined_df = None
        self.lakehouse_info = None
        self.lakehouse_path = None
        self.semantic_model_id = None
        self.semantic_model_name = None

    # Step 1: Data Preparation
    def prepare_data(self):
        """Prepare and join the data for analysis"""
        print("🔄 Step 1: Preparing and Joining Data")
        self.joined_df = create_joined_dataset(self.adobe_df, self.qualtrics_df)
        return self.joined_df is not None

    # Step 2: Lakehouse Creation
    def create_lakehouse(self):
        """Create a new Fabric lakehouse"""
        lakehouse_name = f"AirlineAnalytics_{int(time.time())}"
        print(f"🏗️ Step 2: Creating lakehouse: {lakehouse_name}")

        try:
            # Create lakehouse
            self.lakehouse_info = mssparkutils.lakehouse.create(lakehouse_name)
            print(f"✅ Lakehouse created successfully")
            print(f"   - Name: {self.lakehouse_info['displayName']}")
            print(f"   - ID: {self.lakehouse_info['id']}")

            # Extract OneLake ABFS path
            self.lakehouse_path = self.lakehouse_info["properties"]["abfsPath"]
            print(f"📂 OneLake Path: {self.lakehouse_path}")

            # Wait for lakehouse to be fully provisioned
            print("⏳ Waiting 15 seconds for lakehouse setup...")
            time.sleep(15)
            return True
            
        except Exception as e:
            pass

# Safe plugin registration: try to register GoogleAnalyticsPlugin into PLUGINS
try:
    from plugins.google_analytics.register import register as _ga_register
except ImportError:
    # Plugin package not available in this environment
    pass
except Exception as _ex:
    # Any other error should not break bootstrap
    print(f"Plugin registration import error: {_ex}")
else:
    try:
        _ga_register(globals())
        print("Registered GoogleAnalyticsPlugin")
    except Exception as _e:
        print(f"Failed to register GoogleAnalyticsPlugin: {_e}")
