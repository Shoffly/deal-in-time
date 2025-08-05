import streamlit as st
import pandas as pd
from google.cloud import bigquery
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, timedelta
import hashlib
from google.oauth2 import service_account
from plotly.subplots import make_subplots
import numpy as np
import re

# Authentication credentials (same as tgr.py)
CREDENTIALS = {
    "admin": "8c6976e5b5410415bde908bd4dee15dfb167a9c873fc4bb8a81f6f2ab448a918",  # admin
    "user": "04f8996da763b7a969b1028ee3007569eaf3a635486ddab211d512c85b9df8fb",  # user
    "dina.teilab@sylndr.com": hashlib.sha256("sylndr123".encode()).hexdigest(),
    "mai.sobhy@sylndr.com": hashlib.sha256("sylndr123".encode()).hexdigest(),
    "mostafa.sayed@sylndr.com": hashlib.sha256("sylndr123".encode()).hexdigest(),
    "ahmed.hassan@sylndr.com": hashlib.sha256("sylndr123".encode()).hexdigest(),
    "mohamed.youssef@sylndr.com": hashlib.sha256("sylndr123".encode()).hexdigest(),
    "ahmed.nagy@sylndr.com": hashlib.sha256("sylndr123".encode()).hexdigest(),
    "adel.abuelella@sylndr.com": hashlib.sha256("sylndr123".encode()).hexdigest(),
    "ammar.abdelbaset@sylndr.com": hashlib.sha256("sylndr123".encode()).hexdigest(),
    "youssef.mohamed@sylndr.com": hashlib.sha256("sylndr123".encode()).hexdigest(),
    "abdallah.hazem@sylndr.com": hashlib.sha256("sylndr123".encode()).hexdigest(),
    "mohamed.abdelgalil@sylndr.com": hashlib.sha256("sylndr123".encode()).hexdigest(),
    "mohanad.elgarhy@sylndr.com": hashlib.sha256("sylndr123".encode()).hexdigest(),
}


def check_password():
    """Returns `True` if the user had the correct password."""

    def password_entered():
        """Checks whether a password entered by the user is correct."""
        if st.session_state["username"] in CREDENTIALS and \
                hashlib.sha256(st.session_state["password"].encode()).hexdigest() == CREDENTIALS[
            st.session_state["username"]]:
            st.session_state["password_correct"] = True
            st.session_state["current_user"] = st.session_state["username"]
            del st.session_state["password"]
            del st.session_state["username"]
        else:
            st.session_state["password_correct"] = False

    # Return True if the password is validated
    if st.session_state.get("password_correct", False):
        return True

    # Show input fields for username and password
    st.text_input("Username", key="username")
    st.text_input("Password", type="password", key="password")
    st.button("Login", on_click=password_entered)

    if "password_correct" in st.session_state:
        st.error("😕 User not known or password incorrect")

    return False


# Set page config
st.set_page_config(
    page_title="Dealer Timeline - Activity Overview",
    page_icon="📈",
    layout="wide"
)


@st.cache_data(ttl=3600)
def get_dealer_list():
    """Get list of all dealers for the dropdown"""
    # Try to get credentials from Streamlit secrets first
    try:
        credentials = service_account.Credentials.from_service_account_info(
            st.secrets["service_account"]
        )
    except (KeyError, FileNotFoundError):
        # If secret not found, try to use service_account.json
        try:
            credentials = service_account.Credentials.from_service_account_file(
                'service_account.json'
            )
        except FileNotFoundError:
            st.error(
                "No credentials found. Please configure either Streamlit secrets or provide a service_account.json file.")
            return pd.DataFrame()

    # Create a BigQuery client using the credentials
    client = bigquery.Client(credentials=credentials)

    query = """
    SELECT DISTINCT 
        dealer_code,
        dealer_name
    FROM ajans_dealers.dealers
    WHERE dealer_code IS NOT NULL
    ORDER BY dealer_name
    """

    try:
        df = client.query(query).to_dataframe()
        return df
    except Exception as e:
        st.error(f"Error fetching dealer list: {str(e)}")
        return pd.DataFrame()


@st.cache_data(ttl=1800)  # Cache for 30 minutes
def get_mobay3at_data(dealer_code, months_back=12):
    """Get Mobay3at issuance data from CSV file"""
    try:
        # Read the CSV file
        df = pd.read_csv('mb3 - june july(Sheet1).csv')

        # Clean up column names
        df.columns = ['c_name', 'd_code', 'issue_date']

        # Filter for the specific dealer
        dealer_data = df[df['d_code'] == dealer_code].copy()

        if dealer_data.empty:
            return pd.DataFrame()

        # Parse dates
        dealer_data['issue_date'] = pd.to_datetime(dealer_data['issue_date'], format='%m/%d/%Y')

        # Filter by date range
        cutoff_date = datetime.now() - timedelta(days=months_back * 30)
        dealer_data = dealer_data[dealer_data['issue_date'] >= cutoff_date]

        # Create activity format
        activity_df = pd.DataFrame({
            'activity_date': dealer_data['issue_date'].dt.date,
            'activity_type': ['Mobay3at Issuance'] * len(dealer_data),
            'description': dealer_data['c_name'].apply(lambda x: f'Mobay3at issued for {x}'),
            'amount': [None] * len(dealer_data),
            'extra_info': dealer_data['c_name']
        })

        return activity_df

    except Exception as e:
        st.error(f"Error reading Mobay3at data: {str(e)}")
        return pd.DataFrame()


@st.cache_data(ttl=1800)  # Cache for 30 minutes
def get_dealer_activities(dealer_code, months_back=12):
    """Get all activities for a specific dealer in the last N months"""
    # Try to get credentials from Streamlit secrets first
    try:
        credentials = service_account.Credentials.from_service_account_info(
            st.secrets["service_account"]
        )
    except (KeyError, FileNotFoundError):
        # If secret not found, try to use service_account.json
        try:
            credentials = service_account.Credentials.from_service_account_file(
                'service_account.json'
            )
        except FileNotFoundError:
            st.error(
                "No credentials found. Please configure either Streamlit secrets or provide a service_account.json file.")
            return {}

    # Create a BigQuery client using the credentials
    client = bigquery.Client(credentials=credentials)

    cutoff_date = (datetime.now() - timedelta(days=months_back * 30)).strftime('%Y-%m-%d')

    activities = {}

    # 1. Car purchases (dealer_requests where wholesale_vehicle_sold_date is not null)
    purchases_query = f"""
    SELECT 
        DATE(wholesale_vehicle_sold_date) as activity_date,
        'Car Purchase' as activity_type,
        CONCAT(car_make, ' ', car_model, ' ', CAST(car_year as STRING)) as description,
        vehicle_selling_price as amount,
        buy_now_type,
        request_type,
        sf_vehicle_name
    FROM ajans_dealers.dealer_requests
    WHERE dealer_code = '{dealer_code}'
        AND wholesale_vehicle_sold_date IS NOT NULL
        AND DATE(wholesale_vehicle_sold_date) >= '{cutoff_date}'
    ORDER BY wholesale_vehicle_sold_date DESC
    """

    # 2. Car requests (all requests in dealer_requests)
    requests_query = f"""
    SELECT 
        DATE(vehicle_request_created_at) as activity_date,
        CASE 
            WHEN request_type = 'Showroom' THEN 'Showroom Request'
            WHEN buy_now_type = 'Direct Buying' THEN 'Direct Buying Request'
            ELSE CONCAT(request_type, ' Request')
        END as activity_type,
        CONCAT(car_make, ' ', car_model, ' ', CAST(car_year as STRING)) as description,
        buy_now_price as amount,
        request_status,
        sf_vehicle_name
    FROM ajans_dealers.dealer_requests
    WHERE dealer_code = '{dealer_code}'
        AND DATE(vehicle_request_created_at) >= '{cutoff_date}'
    ORDER BY vehicle_request_created_at DESC
    """

    # 3. Account manager visits
    visits_query = f"""
    SELECT 
        Date as activity_date,
        'Account Manager Visit' as activity_type,
        CONCAT('Visit by ', visitor, ' - ', visit_type) as description,
        NULL as amount,
        next_visit_date
    FROM wholesale_test.visit_form_1
    WHERE Dealer_code = '{dealer_code}'
        AND Date >= '{cutoff_date}'
    ORDER BY Date DESC
    """

    # 4. Wallet top-ups
    topups_query = f"""
    SELECT 
        date(top_up_datetime) as activity_date,
        'Wallet Top-up' as activity_type,
        CONCAT('Top-up via ', payment_method, ' - ', status) as description,
        amount,
        NULL as extra_info
    FROM reporting.wholesale_accounting_top_ups
    WHERE sf_dealer_id = '{dealer_code}'
        AND date(top_up_datetime) >= '{cutoff_date}'
    ORDER BY top_up_datetime DESC
    """

    # 5. Paid showroom exclusivity
    paid_showroom_query = f"""
    SELECT 
        payment_date as activity_date,
        'Paid Showroom Exclusivity' as activity_type,
        CONCAT('Exclusive access to ', c_name) as description,
        payment_amount as amount,
        CASE WHEN returned THEN 'Returned' ELSE 'Active' END as status
    FROM wholesale_test.paid_showroom
    WHERE d_code = '{dealer_code}'
        AND payment_date >= '{cutoff_date}'
    ORDER BY payment_date DESC
    """

    # Execute queries and store results
    queries = {
        'purchases': purchases_query,
        'requests': requests_query,
        'visits': visits_query,
        'topups': topups_query,
        'paid_showroom': paid_showroom_query
    }

    for activity_name, query in queries.items():
        try:
            df = client.query(query).to_dataframe()
            activities[activity_name] = df
        except Exception as e:
            st.error(f"Error fetching {activity_name}: {str(e)}")
            activities[activity_name] = pd.DataFrame()

    # Add Mobay3at data from CSV
    activities['mobay3at'] = get_mobay3at_data(dealer_code, months_back)

    return activities


def extract_vehicle_identifier(row, activity_type):
    """Extract vehicle identifier from different activity types"""
    if activity_type in ['mobay3at', 'paid_showroom']:
        # Direct c_name available
        return row.get('extra_info', row.get('c_name', ''))
    elif activity_type in ['purchases', 'requests']:
        # Use sf_vehicle_name if available
        sf_name = row.get('sf_vehicle_name', '')
        if sf_name:
            return sf_name
        # Fallback: try to extract from description or look for c_name pattern
        desc = str(row.get('description', ''))
        c_match = re.search(r'C-\d+', desc)
        if c_match:
            return c_match.group()
        # If no C- pattern, use the car description as identifier
        return desc
    else:
        # Non-vehicle specific activities
        return None


def create_timeline_chart(activities_dict, dealer_name):
    """Create a timeline chart showing all dealer activities with click interactivity"""

    # Combine all activities into one dataframe
    all_activities = []

    # Color mapping for different activity types
    color_map = {
        'Car Purchase': '#2E8B57',  # Sea Green
        'Showroom Request': '#4169E1',  # Royal Blue
        'Direct Buying Request': '#FF6347',  # Tomato
        'Book a Visit Request': '#9370DB',  # Medium Purple
        'Account Manager Visit': '#FF8C00',  # Dark Orange
        'Wallet Top-up': '#32CD32',  # Lime Green
        'Paid Showroom Exclusivity': '#DC143C',  # Crimson
        'Mobay3at Issuance': '#FFD700'  # Gold
    }

    for activity_type, df in activities_dict.items():
        if not df.empty:
            df_copy = df.copy()
            df_copy['source_table'] = activity_type
            # Add vehicle identifier for connecting related activities
            df_copy['vehicle_id'] = df_copy.apply(lambda row: extract_vehicle_identifier(row, activity_type), axis=1)
            all_activities.append(df_copy)

    if not all_activities:
        return go.Figure().add_annotation(
            text="No activities found for this dealer in the selected time period",
            xref="paper", yref="paper",
            x=0.5, y=0.5, xanchor='center', yanchor='middle',
            showarrow=False, font=dict(size=16)
        )

    # Combine all activities
    combined_df = pd.concat(all_activities, ignore_index=True, sort=False)
    combined_df['activity_date'] = pd.to_datetime(combined_df['activity_date'])
    combined_df = combined_df.sort_values('activity_date')

    # Store the combined dataframe in session state for interactivity
    st.session_state['timeline_data'] = combined_df

    # Check if a vehicle is selected for highlighting
    selected_vehicle = st.session_state.get('selected_vehicle_id', None)

    # Create the timeline chart
    fig = go.Figure()

    # Add traces for each activity type
    for activity_type in combined_df['activity_type'].unique():
        activity_data = combined_df[combined_df['activity_type'] == activity_type]

        # Create hover text and determine highlight status
        hover_text = []
        marker_sizes = []
        marker_opacities = []
        marker_line_widths = []

        for _, row in activity_data.iterrows():
            hover_info = f"<b>{row['activity_type']}</b><br>"
            hover_info += f"Date: {row['activity_date'].strftime('%Y-%m-%d')}<br>"
            hover_info += f"Details: {row['description']}<br>"
            if pd.notna(row.get('amount')) and row['amount'] != 0:
                try:
                    amount_value = float(row['amount']) if row['amount'] is not None else 0
                    hover_info += f"Amount: {amount_value:,.0f} EGP<br>"
                except (ValueError, TypeError):
                    pass  # Skip amount display if conversion fails

            # Add vehicle ID info if available
            if pd.notna(row.get('vehicle_id')) and row['vehicle_id']:
                hover_info += f"Vehicle: {row['vehicle_id']}<br>"
                hover_info += f"<i>Click to highlight related activities</i><br>"

            hover_text.append(hover_info)

            # Determine if this point should be highlighted
            is_related = (selected_vehicle and
                          pd.notna(row.get('vehicle_id')) and
                          row['vehicle_id'] == selected_vehicle)

            if is_related:
                marker_sizes.append(16)  # Larger size for related points
                marker_opacities.append(1.0)
                marker_line_widths.append(4)  # Thicker border
            elif selected_vehicle and pd.notna(row.get('vehicle_id')):
                marker_sizes.append(8)  # Smaller for non-related vehicle activities
                marker_opacities.append(0.3)
                marker_line_widths.append(1)
            else:
                marker_sizes.append(12)  # Normal size
                marker_opacities.append(0.7 if selected_vehicle else 1.0)
                marker_line_widths.append(2)

        # Create custom data for click events
        custom_data = []
        for _, row in activity_data.iterrows():
            custom_data.append({
                'vehicle_id': row.get('vehicle_id', ''),
                'activity_type': row['activity_type'],
                'date': row['activity_date'].strftime('%Y-%m-%d')
            })

        fig.add_trace(go.Scatter(
            x=activity_data['activity_date'],
            y=[activity_type] * len(activity_data),
            mode='markers',
            marker=dict(
                size=marker_sizes,
                color=color_map.get(activity_type, '#1f77b4'),
                symbol='circle',
                line=dict(width=marker_line_widths, color='white'),
                opacity=marker_opacities
            ),
            name=activity_type,
            hovertemplate='%{hovertext}<extra></extra>',
            hovertext=hover_text,
            customdata=[row.get('vehicle_id', '') for _, row in activity_data.iterrows()]
        ))

    # Update layout
    fig.update_layout(
        title=dict(
            text=f"Activity Timeline for {dealer_name}",
            x=0.5,
            font=dict(size=20)
        ),
        xaxis=dict(
            title="Date",
            type="date",
            showgrid=True,
            gridcolor='lightgray'
        ),
        yaxis=dict(
            title="Activity Type",
            showgrid=True,
            gridcolor='lightgray'
        ),
        height=600,
        hovermode='closest',
        showlegend=True,
        legend=dict(
            orientation="v",
            yanchor="top",
            y=1,
            xanchor="left",
            x=1.01
        ),
        margin=dict(r=200)
    )

    return fig


def create_summary_metrics(activities_dict):
    """Create summary metrics for the dealer activities"""

    total_purchases = len(activities_dict.get('purchases', pd.DataFrame()))
    total_requests = len(activities_dict.get('requests', pd.DataFrame()))
    total_visits = len(activities_dict.get('visits', pd.DataFrame()))
    total_topups = len(activities_dict.get('topups', pd.DataFrame()))
    total_paid_showroom = len(activities_dict.get('paid_showroom', pd.DataFrame()))
    total_mobay3at = len(activities_dict.get('mobay3at', pd.DataFrame()))

    # Calculate total spending - convert all to float to avoid Decimal/float mixing
    total_spent = 0.0

    try:
        if not activities_dict.get('purchases', pd.DataFrame()).empty:
            purchases_amount = float(activities_dict['purchases']['amount'].fillna(0).sum())
            total_spent += purchases_amount
    except (ValueError, TypeError):
        pass  # Skip if conversion fails

    try:
        if not activities_dict.get('topups', pd.DataFrame()).empty:
            topups_amount = float(activities_dict['topups']['amount'].fillna(0).sum())
            total_spent += topups_amount
    except (ValueError, TypeError):
        pass  # Skip if conversion fails

    try:
        if not activities_dict.get('paid_showroom', pd.DataFrame()).empty:
            paid_showroom_amount = float(activities_dict['paid_showroom']['amount'].fillna(0).sum())
            total_spent += paid_showroom_amount
    except (ValueError, TypeError):
        pass  # Skip if conversion fails

    return {
        'total_purchases': total_purchases,
        'total_requests': total_requests,
        'total_visits': total_visits,
        'total_topups': total_topups,
        'total_paid_showroom': total_paid_showroom,
        'total_mobay3at': total_mobay3at,
        'total_spent': total_spent
    }


# Main app logic
if check_password():
    st.title("📈 Dealer Activity Timeline")
    st.markdown("*Track all dealer activities over the last 12 months*")

    # Load dealer list
    with st.spinner("Loading dealer list..."):
        dealers_df = get_dealer_list()

    if dealers_df.empty:
        st.error("Unable to load dealer data. Please check your connection.")
        st.stop()

    # Dealer selection
    st.sidebar.header("Dealer Selection")

    # Create a dropdown with dealer names and codes
    dealer_options = []
    for _, row in dealers_df.iterrows():
        dealer_options.append(f"{row['dealer_name']} ({row['dealer_code']})")

    selected_dealer_option = st.sidebar.selectbox(
        "Select a dealer:",
        options=dealer_options,
        index=0
    )

    # Extract dealer code from selection
    selected_dealer_code = selected_dealer_option.split('(')[-1].replace(')', '')
    selected_dealer_name = selected_dealer_option.split(' (')[0]

    # Time period selection
    months_back = st.sidebar.slider(
        "Time period (months)",
        min_value=1,
        max_value=24,
        value=12,
        help="Select how many months back to analyze"
    )

    if selected_dealer_code:
        # Load dealer activities
        with st.spinner(f"Loading activities for {selected_dealer_name}..."):
            activities = get_dealer_activities(selected_dealer_code, months_back)

        # Display summary metrics
        metrics = create_summary_metrics(activities)

        st.subheader("📊 Activity Summary")
        col1, col2, col3, col4 = st.columns(4)
        col5, col6, col7 = st.columns(3)

        with col1:
            st.metric("🚗 Car Purchases", metrics['total_purchases'])
        with col2:
            st.metric("📝 Requests Made", metrics['total_requests'])
        with col3:
            st.metric("👥 AM Visits", metrics['total_visits'])
        with col4:
            st.metric("💰 Wallet Top-ups", metrics['total_topups'])
        with col5:
            st.metric("⭐ Paid Showroom", metrics['total_paid_showroom'])
        with col6:
            st.metric("🏆 Mobay3at Issued", metrics['total_mobay3at'])
        with col7:
            st.metric("💸 Total Spent", f"{metrics['total_spent']:,.0f} EGP")

        # Display timeline chart
        st.subheader("📈 Activity Timeline")

        # Vehicle journey selector
        if 'timeline_data' in st.session_state:
            timeline_data = st.session_state['timeline_data']
            # Get all vehicle IDs that have activities
            vehicle_ids = timeline_data[timeline_data['vehicle_id'].notna() & (timeline_data['vehicle_id'] != '')][
                'vehicle_id'].unique()

            if len(vehicle_ids) > 0:
                st.markdown("**🔍 Vehicle Journey Explorer**")
                col1, col2 = st.columns([3, 1])

                with col1:
                    selected_vehicle = st.selectbox(
                        "Select a vehicle to highlight its journey:",
                        options=['None'] + list(sorted(vehicle_ids)),
                        key='vehicle_selector'
                    )

                with col2:
                    if st.button("Clear Selection"):
                        st.session_state['selected_vehicle_id'] = None
                        st.rerun()

                # Update session state
                if selected_vehicle != 'None':
                    st.session_state['selected_vehicle_id'] = selected_vehicle

                    # Show journey summary
                    vehicle_activities = timeline_data[timeline_data['vehicle_id'] == selected_vehicle].sort_values(
                        'activity_date')
                    if not vehicle_activities.empty:
                        st.info(
                            f"**Vehicle {selected_vehicle} Journey:** {len(vehicle_activities)} activities from {vehicle_activities['activity_date'].min().strftime('%Y-%m-%d')} to {vehicle_activities['activity_date'].max().strftime('%Y-%m-%d')}")

                        # Show journey steps
                        journey_steps = []
                        for _, row in vehicle_activities.iterrows():
                            journey_steps.append(
                                f"• **{row['activity_date'].strftime('%Y-%m-%d')}**: {row['activity_type']} - {row['description']}")

                        with st.expander("📋 View Complete Journey"):
                            st.markdown("<br/>".join(journey_steps), unsafe_allow_html=True)
                else:
                    st.session_state['selected_vehicle_id'] = None

        timeline_fig = create_timeline_chart(activities, selected_dealer_name)
        st.plotly_chart(timeline_fig, use_container_width=True)

        # Detailed activity tables
        st.subheader("📋 Detailed Activity Records")

        # Create tabs for different activity types
        tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
            "🚗 Car Purchases",
            "📝 Requests",
            "👥 Visits",
            "💰 Top-ups",
            "⭐ Paid Showroom",
            "🏆 Mobay3at"
        ])

        with tab1:
            if not activities.get('purchases', pd.DataFrame()).empty:
                st.dataframe(
                    activities['purchases'].drop(columns=['source_table'], errors='ignore'),
                    use_container_width=True
                )
            else:
                st.info("No car purchases found in the selected time period.")

        with tab2:
            if not activities.get('requests', pd.DataFrame()).empty:
                st.dataframe(
                    activities['requests'].drop(columns=['source_table'], errors='ignore'),
                    use_container_width=True
                )
            else:
                st.info("No requests found in the selected time period.")

        with tab3:
            if not activities.get('visits', pd.DataFrame()).empty:
                st.dataframe(
                    activities['visits'].drop(columns=['source_table'], errors='ignore'),
                    use_container_width=True
                )
            else:
                st.info("No visits found in the selected time period.")

        with tab4:
            if not activities.get('topups', pd.DataFrame()).empty:
                st.dataframe(
                    activities['topups'].drop(columns=['source_table'], errors='ignore'),
                    use_container_width=True
                )
            else:
                st.info("No top-ups found in the selected time period.")

        with tab5:
            if not activities.get('paid_showroom', pd.DataFrame()).empty:
                st.dataframe(
                    activities['paid_showroom'].drop(columns=['source_table'], errors='ignore'),
                    use_container_width=True
                )
            else:
                st.info("No paid showroom activities found in the selected time period.")

        with tab6:
            if not activities.get('mobay3at', pd.DataFrame()).empty:
                st.dataframe(
                    activities['mobay3at'].drop(columns=['source_table'], errors='ignore'),
                    use_container_width=True
                )
            else:
                st.info("No Mobay3at issuances found in the selected time period.")

else:
    st.warning("Please log in to access the Dealer Timeline.")
