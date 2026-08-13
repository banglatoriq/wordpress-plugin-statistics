"""
WordPress Plugin Market Intelligence Dashboard (v3)
-----------------------------------------------------
v2 থেকে বদল — মূল সমস্যা সমাধান:
  ১. Tag আর ব্যবহার করা হচ্ছে না filter হিসেবে — কারণ ডেভেলপাররা trending tag
     গায়ে জড়িয়ে দেন, যা নির্ভরযোগ্য না। এখন শুধু "search" (name+description
     এর উপর WordPress.org-এর নিজস্ব relevance ranking) ব্যবহার হয়, আর তার
     উপরে client-side এ description-ভিত্তিক relevance check যোগ করা হয়েছে,
     যাতে শুধু tag-এ মেলা কিন্তু আসলে অপ্রাসঙ্গিক প্লাগইন বাদ পড়ে।
  ২. WordPress.org-এ real category taxonomy নেই — তাই এই টুলে নিজস্ব একটা
     curated category list (Form Builder, Booking, LMS, CRM, ইত্যাদি ৪৫+টা
     পরিচিত, বাস্তব ব্যবহারিক ক্যাটাগরি) দেওয়া আছে, প্রতিটার একটা ভালোভাবে
     বাছাই করা search phrase সহ।
  ৩. নতুন প্রধান ফিচার — "🎯 ক্যাটাগরি স্ক্যানার": এক ক্লিকে ৪৫+টা ক্যাটাগরি
     স্ক্যান করে "চাহিদা" (Demand Score) বনাম "সুযোগ" (Opportunity Score)
     এর একটা quadrant chart + ranked টেবিল দেয় — যাতে এক নজরেই বোঝা যায়
     কোন ক্যাটাগরিতে কাজ করা উচিত।

চালানোর আগে:
    pip install -r requirements.txt
চালানোর কমান্ড:
    streamlit run wp_plugin_intel.py
"""

import time
import requests
import pandas as pd
import numpy as np
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go

API_BASE = "https://api.wordpress.org/plugins/info/1.2/"
STATS_BASE = "https://api.wordpress.org/stats/plugin/1.0/downloads.php"
HEADERS = {"User-Agent": "WP-Plugin-Intel-Dashboard/3.0"}
TOTAL_DIRECTORY_WARNING_THRESHOLD = 20000

st.set_page_config(page_title="WordPress Plugin Market Intelligence", layout="wide")

# ----------------------------------------------------------------------
# কিউরেটেড ক্যাটাগরি লিস্ট — WordPress.org-এর নিজস্ব কোনো category না,
# বাস্তব পরিচিত plugin use-case অনুযায়ী নিজে বাছাই করা। প্রয়োজনে এখানে
# নতুন লাইন যোগ/বাদ দিতে পারেন।
# ----------------------------------------------------------------------
CATEGORY_KEYWORDS = {
    "Form Builder": "form builder",
    "Booking & Appointment": "booking appointment",
    "Page Builder": "page builder",
    "SEO": "seo optimization",
    "Caching / Performance": "page cache performance",
    "Security & Firewall": "security firewall malware",
    "Backup": "backup restore",
    "Membership": "membership restrict content",
    "LMS / Online Course": "lms online course",
    "Affiliate Marketing": "affiliate marketing",
    "Directory / Listing": "business directory listing",
    "Multivendor Marketplace": "multivendor marketplace",
    "Popup / Lead Generation": "popup lead generation",
    "Live Chat": "live chat widget",
    "Email Newsletter": "newsletter email marketing",
    "Social Share": "social share buttons",
    "Related Posts": "related posts",
    "Table Builder": "table builder",
    "PDF Generator": "pdf generator invoice",
    "Invoice / Accounting": "invoice accounting",
    "CRM": "crm customer relationship",
    "Real Estate": "real estate property listing",
    "Job Board": "job board listing",
    "Event Calendar": "event calendar",
    "Restaurant Menu": "restaurant menu food",
    "Portfolio": "portfolio showcase",
    "Image Gallery": "image gallery photo",
    "Slider": "image slider carousel",
    "Testimonials": "testimonial slider",
    "Product Reviews": "product review rating",
    "Coupon / Deals": "coupon deals discount",
    "Multilingual / Translation": "multilingual translate",
    "GDPR / Cookie Consent": "cookie consent gdpr",
    "Custom Fields": "custom fields meta box",
    "Import / Export": "import export csv",
    "Site Migration": "site migration",
    "Maintenance Mode": "maintenance mode coming soon",
    "Redirection / 404": "redirection 404 error",
    "Broken Link Checker": "broken link checker",
    "XML Sitemap": "xml sitemap",
    "Schema Markup": "schema markup structured data",
    "AMP": "amp accelerated mobile pages",
    "WooCommerce Shipping": "woocommerce shipping",
    "WooCommerce Payment Gateway": "woocommerce payment gateway",
    "WooCommerce Subscriptions": "woocommerce subscription",
    "Wishlist": "wishlist woocommerce",
    "Analytics Dashboard": "analytics dashboard",
    "Chatbot": "chatbot ai assistant",
    "Quiz / Survey": "quiz survey poll",
    "Appointment Scheduling (Staff)": "staff scheduling appointment",
    "Digital Downloads": "digital downloads sell files",
    "Landing Page": "landing page builder",
}

QUICK_SCAN_PRESET = [
    "Form Builder", "Booking & Appointment", "LMS / Online Course", "CRM",
    "Real Estate", "Job Board", "Restaurant Menu", "Invoice / Accounting",
    "Directory / Listing", "Multivendor Marketplace", "Membership",
    "Affiliate Marketing", "Popup / Lead Generation", "Quiz / Survey",
    "Digital Downloads",
]


# ----------------------------- API HELPERS -----------------------------

@st.cache_data(ttl=1800, show_spinner=False)
def fetch_plugins_page(keyword, per_page=60, page=1):
    params = {
        "action": "query_plugins",
        "request[search]": keyword,
        "request[per_page]": per_page,
        "request[page]": page,
        "request[fields][active_installs]": "true",
        "request[fields][rating]": "true",
        "request[fields][ratings]": "true",
        "request[fields][downloaded]": "true",
        "request[fields][last_updated]": "true",
        "request[fields][added]": "true",
        "request[fields][tags]": "true",
        "request[fields][short_description]": "true",
    }
    resp = requests.get(API_BASE, params=params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return resp.json()


def fetch_plugins_multi_page(keyword, max_results=150, per_page=60):
    all_plugins, total_info = [], None
    pages_needed = max(1, -(-max_results // per_page))
    for page in range(1, pages_needed + 1):
        result = fetch_plugins_page(keyword, per_page=per_page, page=page)
        if total_info is None:
            total_info = result.get("info", {})
        plugins = result.get("plugins", [])
        if not plugins:
            break
        all_plugins.extend(plugins)
        if len(all_plugins) >= max_results:
            break
    return all_plugins[:max_results], (total_info or {})


@st.cache_data(ttl=1800, show_spinner=False)
def get_plugin_info(slug):
    params = {"action": "plugin_information", "request[slug]": slug}
    resp = requests.get(API_BASE, params=params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return resp.json()


@st.cache_data(ttl=1800, show_spinner=False)
def get_download_history(slug, days=180):
    params = {"slug": slug, "limit": days}
    resp = requests.get(STATS_BASE, params=params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return resp.json()


def plugins_to_df(plugins):
    rows = []
    for p in plugins:
        slug = p.get("slug") or ""
        ratings = p.get("ratings") or {}
        # ratings একটা dict: {"1": count, "2": count, ... "5": count}
        try:
            r1 = int(ratings.get("1", 0) or 0)
            r2 = int(ratings.get("2", 0) or 0)
            total_r = sum(int(v or 0) for v in ratings.values())
        except (ValueError, AttributeError):
            r1 = r2 = total_r = 0
        negative_pct = round((r1 + r2) / total_r * 100, 1) if total_r > 0 else None

        rows.append({
            "নাম": p.get("name"),
            "Slug": slug,
            "Active Installs": p.get("active_installs") or 0,
            "Rating (%)": p.get("rating") or 0,
            "মোট Rating সংখ্যা": p.get("num_ratings") or 0,
            "নেগেটিভ রিভিউ% (১-২★)": negative_pct,
            "১★ সংখ্যা": r1,
            "মোট ডাউনলোড": p.get("downloaded") or 0,
            "তৈরি হয়েছিল": p.get("added"),
            "সর্বশেষ আপডেট": p.get("last_updated"),
            "ভার্সন": p.get("version"),
            "সংক্ষিপ্ত বিবরণ": p.get("short_description") or "",
            # --- গবেষণার জন্য সরাসরি লিংক (হাতে যাচাই করার ধাপ সহজ করতে) ---
            "🔗 প্লাগইন পেজ": f"https://wordpress.org/plugins/{slug}/" if slug else "",
            "💬 Support Forum (unresolved)":
                f"https://wordpress.org/support/plugin/{slug}/unresolved/" if slug else "",
            "⭐ সব রিভিউ": f"https://wordpress.org/support/plugin/{slug}/reviews/" if slug else "",
            "😠 ১-star রিভিউ": f"https://wordpress.org/support/plugin/{slug}/reviews/?filter=1" if slug else "",
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df["সর্বশেষ আপডেট_dt"] = pd.to_datetime(df["সর্বশেষ আপডেট"], errors="coerce", utc=True)
        now = pd.Timestamp.now(tz="UTC")
        df["আপডেট না হওয়া দিন"] = (now - df["সর্বশেষ আপডেট_dt"]).dt.days
    return df


# Streamlit-এ ক্লিকযোগ্য লিংক হিসেবে দেখানোর জন্য column config
LINK_COLUMN_CONFIG = {
    "🔗 প্লাগইন পেজ": st.column_config.LinkColumn("🔗 প্লাগইন", display_text="খুলুন"),
    "💬 Support Forum (unresolved)": st.column_config.LinkColumn("💬 Unresolved", display_text="দেখুন"),
    "⭐ সব রিভিউ": st.column_config.LinkColumn("⭐ রিভিউ", display_text="দেখুন"),
    "😠 ১-star রিভিউ": st.column_config.LinkColumn("😠 ১★", display_text="পড়ুন"),
}


def relevance_filter(df, keyword):
    """
    শুধু tag-এ মিলে যাওয়া (spam) কিন্তু বর্ণনায় প্রাসঙ্গিক না — এমন প্লাগইন
    বাদ দেওয়ার একটা সহজ, স্বচ্ছ চেক। ৪ অক্ষরের বেশি বড় শব্দগুলো নেওয়া হয়
    (ছোট শব্দ যেমন "and", "for" বাদ), description-এ অন্তত একটা মিললে রাখা হয়।
    """
    if df.empty:
        return df, 0, 0
    tokens = [w.lower() for w in keyword.split() if len(w) >= 4]
    if not tokens:
        return df, len(df), 0

    def is_relevant(row):
        text = f"{row['নাম']} {row['সংক্ষিপ্ত বিবরণ']}".lower()
        return any(tok in text for tok in tokens)

    mask = df.apply(is_relevant, axis=1)
    kept, dropped = int(mask.sum()), int((~mask).sum())
    return df[mask].reset_index(drop=True), kept, dropped


def compute_category_metrics(df, total_matching, category_name):
    if df.empty or df["Active Installs"].sum() == 0:
        return {
            "ক্যাটাগরি": category_name, "মোট মিলে যাওয়া প্লাগইন": total_matching,
            "Sample আকার": len(df), "মোট Active Installs": 0,
            "শীর্ষ৩ দখল%": np.nan, "গড় Rating (শীর্ষ১০)": np.nan,
            "Stale% (শীর্ষ১০)": np.nan, "Fragmentation Score": np.nan,
            "Quality Gap Score": np.nan, "Staleness Score": np.nan,
            "Opportunity Score": np.nan, "_log_installs": 0,
        }
    df_sorted = df.sort_values("Active Installs", ascending=False).reset_index(drop=True)
    total_installs = df_sorted["Active Installs"].sum()
    top3_installs = df_sorted.head(3)["Active Installs"].sum()
    top3_share = (top3_installs / total_installs * 100) if total_installs > 0 else 0
    top10 = df_sorted.head(10)
    avg_rating = top10["Rating (%)"].replace(0, np.nan).mean()
    stale_pct = (top10["আপডেট না হওয়া দিন"] > 365).mean() * 100 if len(top10) else np.nan

    fragmentation_score = 100 - top3_share
    quality_gap_score = 100 - avg_rating if pd.notna(avg_rating) else 50  # ডেটা না থাকলে নিরপেক্ষ ধরা
    staleness_score = stale_pct if pd.notna(stale_pct) else 0

    opportunity_score = (
        0.40 * fragmentation_score +
        0.35 * quality_gap_score +
        0.25 * staleness_score
    )

    return {
        "ক্যাটাগরি": category_name,
        "মোট মিলে যাওয়া প্লাগইন": total_matching,
        "Sample আকার": len(df_sorted),
        "মোট Active Installs": int(total_installs),
        "শীর্ষ৩ দখল%": round(top3_share, 1),
        "গড় Rating (শীর্ষ১০)": round(avg_rating, 1) if pd.notna(avg_rating) else None,
        "Stale% (শীর্ষ১০)": round(stale_pct, 1) if pd.notna(stale_pct) else None,
        "Fragmentation Score": round(fragmentation_score, 1),
        "Quality Gap Score": round(quality_gap_score, 1),
        "Staleness Score": round(staleness_score, 1),
        "Opportunity Score": round(opportunity_score, 1),
        "_log_installs": np.log1p(total_installs),
    }


def verdict_label(demand_score, opportunity_score, demand_median, opp_median):
    if demand_score >= demand_median and opportunity_score >= opp_median:
        return "✅ প্রধান সুযোগ"
    if demand_score >= demand_median and opportunity_score < opp_median:
        return "🔴 বড় বাজার, কঠিন প্রতিযোগিতা"
    if demand_score < demand_median and opportunity_score >= opp_median:
        return "🟡 ছোট বাজার, সহজ প্রবেশ"
    return "⚪ কম চাহিদা, কম সুযোগ"


# ----------------------------- UI -----------------------------

st.title("📊 WordPress Plugin Market Intelligence")
st.caption("WordPress.org-এর অফিসিয়াল API থেকে ডেটা টেনে, tag-স্প্যাম এড়িয়ে বাস্তব বাজার বিশ্লেষণ।")

tab_scanner, tab_pain, tab_custom, tab_detail = st.tabs(
    ["🎯 ক্যাটাগরি স্ক্যানার (ধাপ ১)", "😠 Pain Research (ধাপ ২ — সিদ্ধান্তের মূল ধাপ)",
     "🔎 কাস্টম Niche বিশ্লেষণ", "📈 নির্দিষ্ট প্লাগইনের ডাউনলোড ট্রেন্ড"]
)

# ============================ TAB: CATEGORY SCANNER ============================
with tab_scanner:
    st.subheader("একসাথে অনেক ক্যাটাগরি স্ক্যান করে দেখুন — কোথায় সুযোগ বেশি")
    st.caption(
        "প্রতিটা ক্যাটাগরির জন্য একটা বাছাই করা search phrase ব্যবহার হয় (tag না) — "
        "এবং description-ভিত্তিক relevance check দিয়ে অপ্রাসঙ্গিক (শুধু tag-স্প্যাম) ফলাফল বাদ দেওয়া হয়।"
    )

    scan_mode = st.radio("কতগুলো ক্যাটাগরি স্ক্যান করবেন?",
                          ["কুইক স্ক্যান (১৫টা জনপ্রিয় ক্যাটাগরি)", "সব ক্যাটাগরি (৫০টা, বেশি সময় লাগবে)",
                           "নিজে বাছাই করুন"], horizontal=False)

    if scan_mode.startswith("নিজে"):
        selected_categories = st.multiselect("ক্যাটাগরি বাছাই করুন", list(CATEGORY_KEYWORDS.keys()),
                                               default=QUICK_SCAN_PRESET[:5])
    elif scan_mode.startswith("কুইক"):
        selected_categories = QUICK_SCAN_PRESET
    else:
        selected_categories = list(CATEGORY_KEYWORDS.keys())

    sample_per_category = st.slider("প্রতি ক্যাটাগরিতে কতগুলো প্লাগইন sample নেবে", 30, 100, 60, step=10)

    if st.button("🚀 স্ক্যান শুরু করুন", type="primary"):
        if not selected_categories:
            st.warning("কমপক্ষে একটা ক্যাটাগরি বাছাই করুন।")
        else:
            progress = st.progress(0.0, text="শুরু হচ্ছে...")
            results = []
            failures = []
            for i, cat in enumerate(selected_categories):
                keyword = CATEGORY_KEYWORDS[cat]
                progress.progress((i) / len(selected_categories), text=f"স্ক্যান হচ্ছে: {cat}")
                try:
                    plugins, info = fetch_plugins_multi_page(keyword, max_results=sample_per_category)
                    df = plugins_to_df(plugins)
                    df, kept, dropped = relevance_filter(df, keyword)
                    total_matching = info.get("results", len(plugins))
                    metrics = compute_category_metrics(df, total_matching, cat)
                    metrics["Relevance ফিল্টারে বাদ পড়েছে"] = dropped
                    results.append(metrics)
                except Exception as e:
                    failures.append((cat, str(e)))
                time.sleep(0.25)  # WordPress.org API-কে বেশি চাপ না দেওয়ার জন্য
            progress.progress(1.0, text="সম্পন্ন!")
            time.sleep(0.3)
            progress.empty()

            if failures:
                st.warning(f"{len(failures)}টা ক্যাটাগরি আনতে সমস্যা হয়েছে: "
                           + ", ".join(f"{c}" for c, _ in failures))

            result_df = pd.DataFrame(results).dropna(subset=["Opportunity Score"])
            if result_df.empty:
                st.error("কোনো ফলাফল পাওয়া যায়নি — আবার চেষ্টা করুন।")
            else:
                # Demand Score — log-scaled active installs কে ০-১০০ এ normalize করা, এই ব্যাচের মধ্যে আপেক্ষিকভাবে
                min_log, max_log = result_df["_log_installs"].min(), result_df["_log_installs"].max()
                if max_log > min_log:
                    result_df["Demand Score"] = (
                        (result_df["_log_installs"] - min_log) / (max_log - min_log) * 100
                    ).round(1)
                else:
                    result_df["Demand Score"] = 50.0

                demand_median = result_df["Demand Score"].median()
                opp_median = result_df["Opportunity Score"].median()
                result_df["সিদ্ধান্ত"] = result_df.apply(
                    lambda r: verdict_label(r["Demand Score"], r["Opportunity Score"], demand_median, opp_median),
                    axis=1
                )

                st.markdown("### 🗺️ Demand vs Opportunity ম্যাপ")
                st.caption(
                    "উপরে-ডানে (✅) থাকা ক্যাটাগরিগুলোই সবচেয়ে ভালো পছন্দ — বাজারও বড়, প্রবেশও তুলনামূলক সহজ। "
                    "বাবল-এর আকার = কতগুলো প্রতিযোগী প্লাগইন আছে (বড় বাবল = বেশি প্রতিযোগী)।"
                )
                fig = px.scatter(
                    result_df, x="Demand Score", y="Opportunity Score",
                    size="মোট মিলে যাওয়া প্লাগইন", color="সিদ্ধান্ত",
                    hover_name="ক্যাটাগরি",
                    hover_data=["মোট Active Installs", "শীর্ষ৩ দখল%", "গড় Rating (শীর্ষ১০)", "Stale% (শীর্ষ১০)"],
                    size_max=45,
                    color_discrete_map={
                        "✅ প্রধান সুযোগ": "#2ecc71",
                        "🔴 বড় বাজার, কঠিন প্রতিযোগিতা": "#e74c3c",
                        "🟡 ছোট বাজার, সহজ প্রবেশ": "#f1c40f",
                        "⚪ কম চাহিদা, কম সুযোগ": "#95a5a6",
                    },
                )
                fig.add_vline(x=demand_median, line_dash="dash", line_color="gray")
                fig.add_hline(y=opp_median, line_dash="dash", line_color="gray")
                fig.update_layout(height=550, xaxis_title="Demand Score (বাজারের আকার) →",
                                   yaxis_title="Opportunity Score (প্রবেশের সহজতা) →")
                st.plotly_chart(fig, use_container_width=True)

                st.markdown("### 🏆 সেরা পছন্দ (✅ প্রধান সুযোগ)")
                best_picks = result_df[result_df["সিদ্ধান্ত"] == "✅ প্রধান সুযোগ"].sort_values(
                    "Opportunity Score", ascending=False
                )
                if not best_picks.empty:
                    for _, row in best_picks.iterrows():
                        st.markdown(
                            f"**{row['ক্যাটাগরি']}** — বাজারে প্রায় {int(row['মোট Active Installs']):,} active installs, "
                            f"{int(row['মোট মিলে যাওয়া প্লাগইন'])}টা প্রতিযোগী প্লাগইন, "
                            f"শীর্ষ৩ মিলিয়ে মাত্র {row['শীর্ষ৩ দখল%']}% দখল করে আছে"
                            + (f", গড় rating {row['গড় Rating (শীর্ষ১০)']}%" if pd.notna(row['গড় Rating (শীর্ষ১০)']) else "")
                            + (f", শীর্ষ১০-এর {row['Stale% (শীর্ষ১০)']}% আপডেট হয়নি ১ বছরে।" if pd.notna(row['Stale% (শীর্ষ১০)']) else ".")
                        )
                else:
                    st.info("এই স্ক্যানে কোনো ক্যাটাগরি '✅ প্রধান সুযোগ' কোয়াড্রেন্টে পড়েনি — নিচের সম্পূর্ণ টেবিল দেখুন, "
                            "'🟡 সহজ প্রবেশ' ক্যাটাগরিগুলোও বিবেচনা করা যায়।")

                st.markdown("### 📋 সম্পূর্ণ তুলনামূলক টেবিল")
                display_cols = ["ক্যাটাগরি", "সিদ্ধান্ত", "Demand Score", "Opportunity Score",
                                 "মোট Active Installs", "মোট মিলে যাওয়া প্লাগইন", "শীর্ষ৩ দখল%",
                                 "গড় Rating (শীর্ষ১০)", "Stale% (শীর্ষ১০)", "Relevance ফিল্টারে বাদ পড়েছে"]
                st.dataframe(
                    result_df[display_cols].sort_values("Opportunity Score", ascending=False),
                    use_container_width=True, hide_index=True
                )

                csv = result_df.to_csv(index=False).encode("utf-8-sig")
                st.download_button("⬇️ সম্পূর্ণ স্ক্যান রিপোর্ট CSV ডাউনলোড করুন", csv,
                                    "category_opportunity_scan.csv", "text/csv")

                with st.expander("এই স্কোর কীভাবে হিসেব হয় / সীমাবদ্ধতা"):
                    st.markdown("""
**Demand Score** — এই ব্যাচে স্ক্যান করা ক্যাটাগরিগুলোর মধ্যে আপেক্ষিক তুলনা (total active installs,
log-scale এ normalize করা)। এটা শুধু এই নির্দিষ্ট স্ক্যানের মধ্যেই তুলনাযোগ্য, ভিন্ন স্ক্যানের সাথে না।

**Opportunity Score** = 40% Fragmentation (শীর্ষ৩-এর দখল যত কম, স্কোর তত বেশি) +
35% Quality Gap (শীর্ষ প্লাগইনগুলোর rating যত কম, স্কোর তত বেশি) +
25% Staleness (শীর্ষ প্লাগইনগুলোর কতগুলো অবহেলিত/abandoned)।

**সীমাবদ্ধতা:**
- এটা শুধু WordPress.org repository-র ডেটা — CodeCanyon/direct-sale premium plugin ধরা পড়ে না।
- একটা ক্যাটাগরির জন্য একটাই search phrase ব্যবহার হয়েছে — সম্পূর্ণ নিখুঁত না, কিন্তু tag-স্প্যামের
  চেয়ে অনেক বেশি নির্ভরযোগ্য কারণ WordPress.org-এর নিজস্ব relevance-ranked ফলাফল + description-ভিত্তিক
  double-check ব্যবহার হয়েছে।
- চূড়ান্ত সিদ্ধান্তের আগে "✅ প্রধান সুযোগ" ক্যাটাগরিগুলোর শীর্ষ ৫-১০টা প্লাগইনের review/support forum
  সরাসরি পড়ে (কাস্টম বিশ্লেষণ ট্যাব থেকে slug নিয়ে) manually verify করুন।
                    """)

# ============================ TAB: PAIN RESEARCH ============================
with tab_pain:
    st.subheader("প্রতিযোগীদের ইউজাররা ঠিক কী নিয়ে বিরক্ত — সেটাই আপনার প্রোডাক্ট স্পেক")
    st.info(
        "**কেন এই ধাপটাই সবচেয়ে গুরুত্বপূর্ণ:** WordPress.org-এর API শুধু বলে কী কী প্লাগইন *আছে* "
        "(supply)। কিন্তু মানুষ কী *চাইছে অথচ পাচ্ছে না* (pain) — সেটা কোনো API দেয় না, "
        "শুধু support forum আর ১-star রিভিউতে লেখা থাকে। এই ট্যাব সেই পড়ার কাজটা সহজ করে দেয় — "
        "প্রতিটা প্লাগইনের unresolved thread আর নেগেটিভ রিভিউয়ের সরাসরি লিংক এক জায়গায়।"
    )

    pain_keyword = st.text_input(
        "যে niche/ক্যাটাগরি নিয়ে গবেষণা করবেন",
        placeholder="যেমন: business directory listing",
        key="pain_kw"
    )
    pain_top_n = st.slider("শীর্ষ কতগুলো প্লাগইন যাচাই করবেন", 5, 25, 10, key="pain_n")

    st.caption("💡 টিপ: প্রথমে 'ক্যাটাগরি স্ক্যানার' চালিয়ে যে ক্যাটাগরিগুলো ✅ বা উচ্চ Staleness দেখায়, "
               "সেগুলোর keyword এখানে বসান।")

    if st.button("😠 Pain Research শুরু করুন", type="primary", key="pain_btn"):
        if not pain_keyword.strip():
            st.warning("একটা keyword লিখুন।")
        else:
            with st.spinner("প্রতিযোগী প্লাগইন ও তাদের রিভিউ ডেটা আনা হচ্ছে..."):
                try:
                    plugins, info = fetch_plugins_multi_page(pain_keyword.strip(), max_results=100)
                except Exception as e:
                    st.error(f"API request ব্যর্থ: {e}")
                    plugins, info = [], {}

            if not plugins:
                st.warning("কোনো প্লাগইন পাওয়া যায়নি।")
            else:
                df_raw = plugins_to_df(plugins)
                df, kept, dropped = relevance_filter(df_raw, pain_keyword.strip())
                df = df.sort_values("Active Installs", ascending=False).head(pain_top_n).reset_index(drop=True)

                if df.empty:
                    st.warning("Relevance ফিল্টারের পর কিছু বাকি নেই — অন্য keyword চেষ্টা করুন।")
                else:
                    # --- সবচেয়ে "বেদনাদায়ক" প্লাগইন চিহ্নিত করা ---
                    st.markdown("### 🎯 সবচেয়ে বেশি সুযোগ যেখানে")
                    st.caption("বেশি install + বেশি নেগেটিভ রিভিউ + দীর্ঘদিন আপডেট নেই = সবচেয়ে দুর্বল প্রতিযোগী।")

                    scored = df.copy()
                    scored["নেগেটিভ রিভিউ%_fill"] = scored["নেগেটিভ রিভিউ% (১-২★)"].fillna(0)
                    scored["আপডেট না হওয়া দিন_fill"] = scored["আপডেট না হওয়া দিন"].fillna(0)
                    # ইনস্টল বেশি হলে সুযোগ বড়, নেগেটিভ রিভিউ বেশি হলে দুর্বলতা বেশি, পুরনো হলে অবহেলিত
                    scored["দুর্বলতা স্কোর"] = (
                        np.log1p(scored["Active Installs"]) *
                        (1 + scored["নেগেটিভ রিভিউ%_fill"] / 100) *
                        (1 + (scored["আপডেট না হওয়া দিন_fill"] / 365).clip(0, 3))
                    ).round(1)
                    scored = scored.sort_values("দুর্বলতা স্কোর", ascending=False)

                    top_weak = scored.head(3)
                    for _, row in top_weak.iterrows():
                        neg = row["নেগেটিভ রিভিউ% (১-২★)"]
                        stale_days = row["আপডেট না হওয়া দিন"]
                        bits = [f"{int(row['Active Installs']):,} active installs"]
                        if pd.notna(neg):
                            bits.append(f"{neg}% রিভিউ নেগেটিভ (১-২★)")
                        if pd.notna(stale_days):
                            if stale_days > 365:
                                bits.append(f"**{int(stale_days)} দিন ধরে আপডেট নেই** ⚠️")
                            else:
                                bits.append(f"{int(stale_days)} দিন আগে আপডেট হয়েছে")
                        st.markdown(f"**{row['নাম']}** — " + ", ".join(bits))
                        st.markdown(
                            f"　→ [😠 ১-star রিভিউ পড়ুন]({row['😠 ১-star রিভিউ']}) ・ "
                            f"[💬 Unresolved support thread]({row['💬 Support Forum (unresolved)']})"
                        )

                    st.divider()
                    st.markdown("### 📋 সব প্রতিযোগী — রিভিউ ও ফোরাম লিংক সহ")
                    st.caption("প্রতিটা লিংকে ক্লিক করে সরাসরি WordPress.org-এ গিয়ে পড়ুন। "
                               "যে অভিযোগ ৩+ বার ফিরে আসে, সেটাই আপনার প্রোডাক্ট স্পেক।")

                    show_cols = [
                        "নাম", "Active Installs", "Rating (%)", "নেগেটিভ রিভিউ% (১-২★)",
                        "১★ সংখ্যা", "আপডেট না হওয়া দিন",
                        "😠 ১-star রিভিউ", "💬 Support Forum (unresolved)", "⭐ সব রিভিউ", "🔗 প্লাগইন পেজ",
                    ]
                    st.dataframe(
                        scored[show_cols],
                        use_container_width=True, hide_index=True,
                        column_config=LINK_COLUMN_CONFIG,
                    )

                    # --- গবেষণার নোট টেমপ্লেট ---
                    with st.expander("📝 গবেষণার নোট টেমপ্লেট (কপি করে ব্যবহার করুন)"):
                        st.code(f"""# Pain Research: {pain_keyword.strip()}
তারিখ: (আজকের তারিখ)

## যে প্লাগইনগুলো পড়েছি
1. {top_weak.iloc[0]['নাম'] if len(top_weak) > 0 else '...'}
2. {top_weak.iloc[1]['নাম'] if len(top_weak) > 1 else '...'}
3. {top_weak.iloc[2]['নাম'] if len(top_weak) > 2 else '...'}

## বারবার ফিরে আসা অভিযোগ (৩+ বার দেখলে এখানে লিখুন)
- [ ] অভিযোগ ১:            (কতবার দেখেছি: __)
- [ ] অভিযোগ ২:            (কতবার দেখেছি: __)
- [ ] অভিযোগ ৩:            (কতবার দেখেছি: __)

## ইউজাররা যে ফিচার চেয়েছে কিন্তু পায়নি
- [ ]
- [ ]

## সিদ্ধান্ত
এই niche-এ কাজ করব? হ্যাঁ / না — কারণ:
""", language="markdown")

                    csv = scored.to_csv(index=False).encode("utf-8-sig")
                    st.download_button("⬇️ লিংক সহ CSV ডাউনলোড করুন", csv,
                                        f"pain_research_{pain_keyword.strip().replace(' ', '_')}.csv",
                                        "text/csv")


# ============================ TAB: CUSTOM NICHE ANALYSIS ============================
with tab_custom:
    st.subheader("নিজের একটা নির্দিষ্ট keyword/niche বিস্তারিত বিশ্লেষণ করুন")
    st.caption("কিউরেটেড লিস্টে নেই এমন কোনো specific niche যাচাই করতে চাইলে এখানে লিখুন।")

    niche_keyword = st.text_input("Niche / Keyword লিখুন", placeholder="যেমন: restaurant menu builder")
    sample_size = st.slider("Sample size", 50, 300, 150, step=50, key="custom_sample")

    if st.button("📊 বিশ্লেষণ করুন", type="primary", key="custom_btn"):
        if not niche_keyword.strip():
            st.warning("একটা keyword লিখুন।")
        else:
            with st.spinner("আনা হচ্ছে..."):
                try:
                    plugins, info = fetch_plugins_multi_page(niche_keyword.strip(), max_results=sample_size)
                except Exception as e:
                    st.error(f"API request ব্যর্থ: {e}")
                    plugins, info = [], {}

            total_matching = info.get("results", len(plugins)) if info else len(plugins)
            if not plugins:
                st.warning("কোনো প্লাগইন পাওয়া যায়নি।")
            else:
                df_raw = plugins_to_df(plugins)
                df, kept, dropped = relevance_filter(df_raw, niche_keyword.strip())
                st.caption(f"মোট {len(df_raw)}টার মধ্যে relevance check-এ {dropped}টা বাদ পড়েছে, {kept}টা রাখা হয়েছে।")

                if total_matching > TOTAL_DIRECTORY_WARNING_THRESHOLD:
                    st.warning(f"⚠️ {total_matching:,} — এই সংখ্যা পুরো ডিরেক্টরির কাছাকাছি, keyword আরও নির্দিষ্ট করুন।")

                metrics = compute_category_metrics(df, total_matching, niche_keyword.strip())
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("মোট মিলে যাওয়া", f"{metrics['মোট মিলে যাওয়া প্লাগইন']:,}")
                c2.metric("মোট Active Installs (sample)", f"{metrics['মোট Active Installs']:,}")
                c3.metric("শীর্ষ৩ দখল", f"{metrics['শীর্ষ৩ দখল%']}%" if metrics['শীর্ষ৩ দখল%'] is not None else "N/A")
                c4.metric("Opportunity Score", f"{metrics['Opportunity Score']:.0f}/100"
                          if metrics['Opportunity Score'] is not None else "N/A")

                df_sorted = df.sort_values("Active Installs", ascending=False)
                st.dataframe(
                    df_sorted.drop(columns=["সর্বশেষ আপডেট_dt"], errors="ignore").head(25),
                    use_container_width=True, hide_index=True
                )
                fig = px.bar(df_sorted.head(15), x="নাম", y="Active Installs",
                             color="Rating (%)", color_continuous_scale="RdYlGn",
                             title=f"'{niche_keyword}' — শীর্ষ ১৫ প্লাগইন")
                fig.update_layout(xaxis_tickangle=-40, height=420)
                st.plotly_chart(fig, use_container_width=True)

                csv = df_sorted.to_csv(index=False).encode("utf-8-sig")
                st.download_button("⬇️ CSV ডাউনলোড করুন", csv,
                                    f"niche_{niche_keyword.strip().replace(' ', '_')}.csv", "text/csv")

# ============================ TAB: PLUGIN DETAIL ============================
with tab_detail:
    st.subheader("একটা নির্দিষ্ট প্লাগইনের বিস্তারিত তথ্য ও ডাউনলোড ট্রেন্ড")
    slug_input = st.text_input("প্লাগইনের slug (যেমন wordpress.org/plugins/**akismet**/)", key="slug_detail")
    days = st.slider("কতদিনের history", 30, 365, 180, step=30)

    if st.button("📥 তথ্য আনুন", type="primary", key="detail_btn"):
        if not slug_input.strip():
            st.warning("একটা slug লিখুন।")
        else:
            with st.spinner("আনা হচ্ছে..."):
                try:
                    info = get_plugin_info(slug_input.strip())
                except Exception as e:
                    st.error(f"ব্যর্থ: {e}")
                    info = None
                try:
                    history = get_download_history(slug_input.strip(), days=days)
                except Exception as e:
                    st.error(f"ব্যর্থ: {e}")
                    history = None

            if info and "error" not in info:
                c1, c2, c3, c4 = st.columns(4)
                installs = info.get("active_installs")
                c1.metric("Active Installs", f"{installs:,}" if isinstance(installs, int) else "N/A")
                downloaded = info.get("downloaded")
                c2.metric("মোট ডাউনলোড", f"{downloaded:,}" if isinstance(downloaded, int) else "N/A")
                c3.metric("Rating", f"{info.get('rating', 'N/A')}%")
                c4.metric("মোট রিভিউ", info.get("num_ratings", "N/A"))
                st.write(f"**তৈরি হয়েছিল:** {info.get('added', 'N/A')} | "
                         f"**সর্বশেষ আপডেট:** {info.get('last_updated', 'N/A')} | "
                         f"**ভার্সন:** {info.get('version', 'N/A')}")
                if info.get("tags"):
                    tag_vals = info["tags"].values() if isinstance(info["tags"], dict) else info["tags"]
                    st.write("**ট্যাগ (শুধু তথ্যের জন্য, filter হিসেবে না):**", ", ".join(tag_vals))
            elif info and "error" in info:
                st.error(f"প্লাগইন পাওয়া যায়নি: {info.get('error')}")

            if history and isinstance(history, dict) and history:
                hist_df = pd.DataFrame([{"তারিখ": d, "ডাউনলোড": int(v)} for d, v in history.items()])
                hist_df["তারিখ"] = pd.to_datetime(hist_df["তারিখ"])
                hist_df = hist_df.sort_values("তারিখ")
                fig = go.Figure()
                fig.add_trace(go.Scatter(x=hist_df["তারিখ"], y=hist_df["ডাউনলোড"], mode="lines", fill="tozeroy"))
                fig.update_layout(title=f"'{slug_input}' — গত {days} দিনের দৈনিক ডাউনলোড", height=400)
                st.plotly_chart(fig, use_container_width=True)

                if len(hist_df) >= 14:
                    recent_avg = hist_df.tail(7)["ডাউনলোড"].mean()
                    previous_avg = hist_df.iloc[-14:-7]["ডাউনলোড"].mean()
                    if previous_avg > 0:
                        pct_change = ((recent_avg - previous_avg) / previous_avg) * 100
                        if pct_change > 5:
                            st.success(f"📈 বৃদ্ধি পাচ্ছে ({pct_change:+.1f}%)")
                        elif pct_change < -5:
                            st.error(f"📉 কমছে ({pct_change:.1f}%)")
                        else:
                            st.info(f"➡️ স্থিতিশীল ({pct_change:+.1f}%)")
            elif history is not None:
                st.warning("Download history পাওয়া যায়নি।")

st.divider()
st.caption("তথ্যসূত্র: api.wordpress.org/plugins/info/1.2/ ও api.wordpress.org/stats/plugin/1.0/downloads.php")
