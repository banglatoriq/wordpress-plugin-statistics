"""
WordPress Plugin Market Intelligence Dashboard
-----------------------------------------------
WordPress.org এর অফিসিয়াল Plugin API থেকে সরাসরি ডেটা টেনে এনে দেখায়:
  - Tag/keyword দিয়ে প্লাগইন খুঁজুন (কতগুলো আছে, active installs, rating, তারিখ)
  - একটা নির্দিষ্ট প্লাগইনের ডাউনলোড ট্রেন্ড (বাড়ছে/কমছে) চার্ট সহ
  - জনপ্রিয় ট্যাগ (hot tags) — category-এর কাছাকাছি একটা signal

চালানোর আগে:
    pip install streamlit requests pandas plotly

চালানোর কমান্ড:
    streamlit run wp_plugin_intel.py

গুরুত্বপূর্ণ নোট: WordPress.org নিজে থেকে ইউজারের সার্চ query (মানুষ কী লিখে
সার্চ করছে) পাবলিকলি শেয়ার করে না — এই টুল সেই ডেটা দেয় না। এর বদলে
"Hot Tags" ট্যাব দিয়ে কোন বিষয় জনপ্রিয় তার একটা proxy সংকেত পাওয়া যায়;
প্রকৃত সার্চ-কীওয়ার্ড গবেষণার জন্য Google Trends বা Ahrefs/SEMrush ব্যবহার করুন।
"""

import requests
import pandas as pd
import streamlit as st
import plotly.graph_objects as go
from datetime import datetime

API_BASE = "https://api.wordpress.org/plugins/info/1.2/"
STATS_BASE = "https://api.wordpress.org/stats/plugin/1.0/downloads.php"
HEADERS = {"User-Agent": "WP-Plugin-Intel-Dashboard/1.0"}

st.set_page_config(page_title="WordPress Plugin Market Intelligence", layout="wide")


# ----------------------------- API HELPERS -----------------------------

@st.cache_data(ttl=1800, show_spinner=False)
def query_plugins(tag=None, search=None, author=None, browse=None, per_page=50, page=1):
    """Tag/keyword/author দিয়ে প্লাগইন লিস্ট আনে। browse: popular/new/updated ইত্যাদি।"""
    params = {
        "action": "query_plugins",
        "request[per_page]": per_page,
        "request[page]": page,
        "request[fields][active_installs]": "true",
        "request[fields][rating]": "true",
        "request[fields][ratings]": "true",
        "request[fields][downloaded]": "true",
        "request[fields][last_updated]": "true",
        "request[fields][added]": "true",
        "request[fields][tags]": "true",
    }
    if search:
        params["request[search]"] = search
    elif tag:
        params["request[tag]"] = tag
    elif author:
        params["request[author]"] = author
    if browse:
        params["request[browse]"] = browse

    resp = requests.get(API_BASE, params=params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return resp.json()


@st.cache_data(ttl=1800, show_spinner=False)
def get_plugin_info(slug):
    """একটা নির্দিষ্ট প্লাগইনের সম্পূর্ণ তথ্য (রিলিজ তারিখ, active installs, ভার্সন ইত্যাদি)।"""
    params = {"action": "plugin_information", "request[slug]": slug}
    resp = requests.get(API_BASE, params=params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return resp.json()


@st.cache_data(ttl=1800, show_spinner=False)
def get_download_history(slug, days=180):
    """গত N দিনের প্রতিদিনের ডাউনলোড সংখ্যা — {তারিখ: সংখ্যা} আকারে।"""
    params = {"slug": slug, "limit": days}
    resp = requests.get(STATS_BASE, params=params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return resp.json()


@st.cache_data(ttl=1800, show_spinner=False)
def get_hot_tags():
    params = {"action": "hot_tags"}
    resp = requests.get(API_BASE, params=params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return resp.json()


def unix_to_date(ts):
    try:
        return datetime.utcfromtimestamp(int(ts)).strftime("%Y-%m-%d")
    except (ValueError, TypeError):
        return str(ts)


# ----------------------------- UI -----------------------------

st.title("📊 WordPress Plugin Market Intelligence")
st.caption("WordPress.org প্লাগইন ডিরেক্টরি থেকে সরাসরি অফিসিয়াল API দিয়ে ডেটা টেনে আনা হচ্ছে।")

tab_search, tab_detail, tab_tags = st.tabs(
    ["🔍 প্লাগইন খুঁজুন", "📈 নির্দিষ্ট প্লাগইনের বিস্তারিত + ডাউনলোড ট্রেন্ড", "🏷️ জনপ্রিয় ট্যাগ"]
)

# ---- TAB 1: SEARCH ----
with tab_search:
    st.subheader("Tag, keyword, বা author দিয়ে প্লাগইন খুঁজুন")

    col1, col2, col3 = st.columns(3)
    with col1:
        mode = st.radio("খোঁজার ধরন", ["Keyword", "Tag", "Author"], horizontal=True)
    with col2:
        query_value = st.text_input("লিখুন (যেমন: seo, directory, ecommerce)")
    with col3:
        browse = st.selectbox("সাজানোর নিয়ম", [None, "popular", "new", "updated"], index=1,
                               format_func=lambda x: "ডিফল্ট" if x is None else x)

    per_page = st.slider("কতগুলো ফলাফল দেখাবে", 10, 100, 30, step=10)

    if st.button("🔎 খুঁজুন", type="primary"):
        if not query_value.strip():
            st.warning("কিছু একটা লিখুন — keyword, tag, বা author name।")
        else:
            with st.spinner("WordPress.org থেকে ডেটা আনা হচ্ছে..."):
                try:
                    kwargs = {"browse": browse, "per_page": per_page}
                    if mode == "Keyword":
                        kwargs["search"] = query_value
                    elif mode == "Tag":
                        kwargs["tag"] = query_value
                    else:
                        kwargs["author"] = query_value
                    result = query_plugins(**kwargs)
                except Exception as e:
                    st.error(f"API request ব্যর্থ হয়েছে: {e}")
                    result = None

            if result:
                info = result.get("info", {})
                plugins = result.get("plugins", [])
                st.success(
                    f"মোট {info.get('results', len(plugins))}টা প্লাগইন পাওয়া গেছে "
                    f"({info.get('pages', 1)} পৃষ্ঠা) — এখানে প্রথম {len(plugins)}টা দেখানো হচ্ছে।"
                )

                rows = []
                for p in plugins:
                    rows.append({
                        "নাম": p.get("name"),
                        "Slug": p.get("slug"),
                        "Active Installs": p.get("active_installs"),
                        "Rating (%)": p.get("rating"),
                        "মোট Rating সংখ্যা": p.get("num_ratings"),
                        "মোট ডাউনলোড": p.get("downloaded"),
                        "তৈরি হয়েছিল": unix_to_date(p.get("added")) if str(p.get("added", "")).isdigit()
                                        else p.get("added"),
                        "সর্বশেষ আপডেট": p.get("last_updated"),
                        "ভার্সন": p.get("version"),
                    })
                df = pd.DataFrame(rows)
                st.dataframe(df, use_container_width=True, hide_index=True)

                csv = df.to_csv(index=False).encode("utf-8-sig")
                st.download_button("⬇️ CSV ডাউনলোড করুন", csv, "wp_plugins_search.csv", "text/csv")

# ---- TAB 2: PLUGIN DETAIL + DOWNLOAD TREND ----
with tab_detail:
    st.subheader("একটা নির্দিষ্ট প্লাগইনের বিস্তারিত তথ্য")
    slug_input = st.text_input(
        "প্লাগইনের slug লিখুন (URL থেকে পাবেন, যেমন wordpress.org/plugins/**akismet**/)",
        key="slug_detail"
    )
    days = st.slider("কতদিনের ডাউনলোড history দেখাবেন", 30, 365, 180, step=30)

    if st.button("📥 তথ্য আনুন", type="primary"):
        if not slug_input.strip():
            st.warning("একটা plugin slug লিখুন।")
        else:
            with st.spinner("তথ্য আনা হচ্ছে..."):
                try:
                    info = get_plugin_info(slug_input.strip())
                except Exception as e:
                    st.error(f"Plugin info আনতে ব্যর্থ: {e}")
                    info = None
                try:
                    history = get_download_history(slug_input.strip(), days=days)
                except Exception as e:
                    st.error(f"Download history আনতে ব্যর্থ: {e}")
                    history = None

            if info and "error" not in info:
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Active Installs", f"{info.get('active_installs', 'N/A'):,}"
                          if isinstance(info.get("active_installs"), int) else info.get("active_installs", "N/A"))
                c2.metric("মোট ডাউনলোড (all-time)", f"{info.get('downloaded', 'N/A'):,}"
                          if isinstance(info.get("downloaded"), int) else info.get("downloaded", "N/A"))
                c3.metric("Rating", f"{info.get('rating', 'N/A')}%")
                c4.metric("মোট রিভিউ", info.get("num_ratings", "N/A"))

                st.write(f"**তৈরি হয়েছিল (added):** {info.get('added', 'N/A')}")
                st.write(f"**সর্বশেষ আপডেট:** {info.get('last_updated', 'N/A')}")
                st.write(f"**বর্তমান ভার্সন:** {info.get('version', 'N/A')}")
                if info.get("tags"):
                    st.write("**ট্যাগ:**", ", ".join(info["tags"].values())
                             if isinstance(info["tags"], dict) else info["tags"])
            elif info and "error" in info:
                st.error(f"প্লাগইন পাওয়া যায়নি: {info.get('error')}")

            if history and isinstance(history, dict) and history:
                hist_df = pd.DataFrame(
                    [{"তারিখ": d, "ডাউনলোড": int(v)} for d, v in history.items()]
                )
                hist_df["তারিখ"] = pd.to_datetime(hist_df["তারিখ"])
                hist_df = hist_df.sort_values("তারিখ")

                fig = go.Figure()
                fig.add_trace(go.Scatter(
                    x=hist_df["তারিখ"], y=hist_df["ডাউনলোড"],
                    mode="lines", fill="tozeroy", name="দৈনিক ডাউনলোড"
                ))
                fig.update_layout(
                    title=f"'{slug_input}' — গত {days} দিনের দৈনিক ডাউনলোড",
                    xaxis_title="তারিখ", yaxis_title="ডাউনলোড সংখ্যা",
                    height=420,
                )
                st.plotly_chart(fig, use_container_width=True)

                # ট্রেন্ড হিসেব — শেষ ৭ দিন বনাম তার আগের ৭ দিন
                if len(hist_df) >= 14:
                    recent_avg = hist_df.tail(7)["ডাউনলোড"].mean()
                    previous_avg = hist_df.iloc[-14:-7]["ডাউনলোড"].mean()
                    if previous_avg > 0:
                        pct_change = ((recent_avg - previous_avg) / previous_avg) * 100
                        if pct_change > 5:
                            st.success(f"📈 ডাউনলোড ট্রেন্ড **বৃদ্ধি পাচ্ছে** (গত ৭ দিন আগের ৭ দিনের চেয়ে {pct_change:.1f}% বেশি)")
                        elif pct_change < -5:
                            st.error(f"📉 ডাউনলোড ট্রেন্ড **কমছে** (গত ৭ দিন আগের ৭ দিনের চেয়ে {abs(pct_change):.1f}% কম)")
                        else:
                            st.info(f"➡️ ডাউনলোড মোটামুটি **স্থিতিশীল** ({pct_change:+.1f}%)")

                csv2 = hist_df.to_csv(index=False).encode("utf-8-sig")
                st.download_button("⬇️ ডাউনলোড history CSV", csv2, f"{slug_input}_downloads.csv", "text/csv")
            elif history is not None:
                st.warning("এই slug-এর জন্য কোনো download history পাওয়া যায়নি।")

# ---- TAB 3: HOT TAGS ----
with tab_tags:
    st.subheader("জনপ্রিয় ট্যাগ (Hot Tags)")
    st.caption("এটা official 'category' না — কিন্তু কোন বিষয় নিয়ে বেশি প্লাগইন/আগ্রহ আছে তার একটা সংকেত দেয়।")

    if st.button("🏷️ ট্যাগ লিস্ট আনুন"):
        with st.spinner("আনা হচ্ছে..."):
            try:
                tags_result = get_hot_tags()
            except Exception as e:
                st.error(f"Hot tags আনতে ব্যর্থ: {e}")
                tags_result = None

        if tags_result:
            if isinstance(tags_result, dict):
                tag_rows = [{"ট্যাগ": k, "নাম": v.get("name", k) if isinstance(v, dict) else v,
                             "count": v.get("count") if isinstance(v, dict) else None}
                            for k, v in tags_result.items()]
            elif isinstance(tags_result, list):
                tag_rows = [{"ট্যাগ": t.get("slug", t) if isinstance(t, dict) else t,
                             "নাম": t.get("name", "") if isinstance(t, dict) else "",
                             "count": t.get("count") if isinstance(t, dict) else None}
                            for t in tags_result]
            else:
                tag_rows = []

            if tag_rows:
                tag_df = pd.DataFrame(tag_rows)
                st.dataframe(tag_df, use_container_width=True, hide_index=True)
                if "count" in tag_df.columns and tag_df["count"].notna().any():
                    st.bar_chart(tag_df.set_index("ট্যাগ")["count"])
            else:
                st.json(tags_result)

st.divider()
st.caption(
    "তথ্যসূত্র: api.wordpress.org/plugins/info/1.2/ (query_plugins, plugin_information, hot_tags) "
    "এবং api.wordpress.org/stats/plugin/1.0/downloads.php — এগুলো WordPress.org-এর নিজস্ব public API।"
)
