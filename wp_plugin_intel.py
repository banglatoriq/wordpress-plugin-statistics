"""
WordPress Plugin Market Intelligence Dashboard (v2)
-----------------------------------------------------
পরিবর্তন (v1 এর সমস্যা ঠিক করা হয়েছে):
  - আগের ভার্সনে `tag` + `browse=popular` একসাথে পাঠানো হতো, যা WordPress.org
    API রিলায়েবলি সাপোর্ট করে না — tag exact-match না হলে পুরো ডিরেক্টরি
    (৬০ হাজার+ প্লাগইন) ফেরত আসতো, filter কাজ করতো না।
  - এখন থেকে filter (keyword/tag) আর sort আলাদা করা হয়েছে — filter API দিয়ে,
    sort client-side এ (pandas দিয়ে) — এটা নির্ভরযোগ্য।
  - নতুন যোগ হয়েছে: "📊 মার্কেট অপরচুনিটি অ্যানালাইসিস" ট্যাব — একটা niche/keyword
    দিলে প্রতিযোগিতার মাত্রা, বাজারের আকার, quality gap, আর stale/abandoned
    প্লাগইনের সংকেত বিশ্লেষণ করে বলে দেয় সেই niche-এ নতুন প্লাগইন বানানো
    যুক্তিসঙ্গত কিনা।

চালানোর আগে:
    pip install -r requirements.txt
চালানোর কমান্ড:
    streamlit run wp_plugin_intel.py
"""

import requests
import pandas as pd
import streamlit as st
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime, timezone

API_BASE = "https://api.wordpress.org/plugins/info/1.2/"
STATS_BASE = "https://api.wordpress.org/stats/plugin/1.0/downloads.php"
HEADERS = {"User-Agent": "WP-Plugin-Intel-Dashboard/2.0"}
TOTAL_DIRECTORY_WARNING_THRESHOLD = 20000  # এর বেশি ফলাফল মানে সম্ভবত filter কাজ করেনি

st.set_page_config(page_title="WordPress Plugin Market Intelligence", layout="wide")


# ----------------------------- API HELPERS -----------------------------

@st.cache_data(ttl=1800, show_spinner=False)
def fetch_plugins_page(mode, query_value, per_page=100, page=1):
    """
    mode: 'search' (keyword, full-text — সবচেয়ে নির্ভরযোগ্য) বা 'tag' (exact slug match)।
    browse প্যারামিটার ইচ্ছাকৃতভাবে বাদ দেওয়া হয়েছে — filter+browse একসাথে
    রিলায়েবল না, তাই sorting client-side এ করা হয়।
    """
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
        "request[fields][short_description]": "true",
    }
    params[f"request[{mode}]"] = query_value

    resp = requests.get(API_BASE, params=params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return resp.json()


def fetch_plugins_multi_page(mode, query_value, max_results=200, per_page=100):
    """একাধিক পেজ টেনে একটা বড় sample জোগাড় করে (market analysis-এর জন্য)।"""
    all_plugins = []
    total_info = None
    pages_needed = max(1, -(-max_results // per_page))  # ceil division
    for page in range(1, pages_needed + 1):
        result = fetch_plugins_page(mode, query_value, per_page=per_page, page=page)
        if total_info is None:
            total_info = result.get("info", {})
        plugins = result.get("plugins", [])
        if not plugins:
            break
        all_plugins.extend(plugins)
        if len(all_plugins) >= max_results:
            break
    return all_plugins[:max_results], total_info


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


@st.cache_data(ttl=1800, show_spinner=False)
def get_hot_tags():
    params = {"action": "hot_tags"}
    resp = requests.get(API_BASE, params=params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return resp.json()


def plugins_to_df(plugins):
    rows = []
    for p in plugins:
        rows.append({
            "নাম": p.get("name"),
            "Slug": p.get("slug"),
            "Active Installs": p.get("active_installs") or 0,
            "Rating (%)": p.get("rating") or 0,
            "মোট Rating সংখ্যা": p.get("num_ratings") or 0,
            "মোট ডাউনলোড": p.get("downloaded") or 0,
            "তৈরি হয়েছিল": p.get("added"),
            "সর্বশেষ আপডেট": p.get("last_updated"),
            "ভার্সন": p.get("version"),
            "সংক্ষিপ্ত বিবরণ": p.get("short_description"),
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df["সর্বশেষ আপডেট_dt"] = pd.to_datetime(df["সর্বশেষ আপডেট"], errors="coerce", utc=True)
        now = pd.Timestamp.now(tz="UTC")
        df["আপডেট না হওয়া দিন"] = (now - df["সর্বশেষ আপডেট_dt"]).dt.days
    return df


# ----------------------------- UI -----------------------------

st.title("📊 WordPress Plugin Market Intelligence")
st.caption("WordPress.org প্লাগইন ডিরেক্টরির অফিসিয়াল API থেকে সরাসরি ডেটা টেনে বাজার বিশ্লেষণ।")

tab_opportunity, tab_search, tab_detail, tab_tags = st.tabs(
    ["📊 মার্কেট অপরচুনিটি অ্যানালাইসিস", "🔍 প্লাগইন খুঁজুন (তালিকা)",
     "📈 নির্দিষ্ট প্লাগইনের ডাউনলোড ট্রেন্ড", "🏷️ জনপ্রিয় ট্যাগ"]
)

# ---- TAB: MARKET OPPORTUNITY ANALYSIS (মূল উত্তর) ----
with tab_opportunity:
    st.subheader("একটা niche/keyword-এ প্লাগইন বানানো লাভজনক হবে কিনা যাচাই করুন")
    st.caption(
        "উদাহরণ: 'restaurant menu', 'invoice', 'affiliate', 'booking calendar', "
        "'real estate listing' — যত নির্দিষ্ট (specific) কীওয়ার্ড দেবেন, ফলাফল তত বেশি অর্থবহ হবে। "
        "খুব সাধারণ কীওয়ার্ড (যেমন শুধু 'seo') বিশাল, saturated market দেখাবে।"
    )

    niche_keyword = st.text_input("Niche / Keyword লিখুন", key="niche_input",
                                   placeholder="যেমন: restaurant menu builder")
    sample_size = st.slider("কতগুলো প্লাগইন বিশ্লেষণ করবে (sample size)", 50, 300, 150, step=50)

    if st.button("📊 বিশ্লেষণ করুন", type="primary"):
        if not niche_keyword.strip():
            st.warning("একটা keyword লিখুন।")
        else:
            with st.spinner("প্লাগইন ডেটা টেনে বিশ্লেষণ করা হচ্ছে..."):
                try:
                    plugins, info = fetch_plugins_multi_page("search", niche_keyword.strip(),
                                                               max_results=sample_size)
                except Exception as e:
                    st.error(f"API request ব্যর্থ হয়েছে: {e}")
                    plugins, info = [], {}

            total_matching = info.get("results", len(plugins)) if info else len(plugins)

            if not plugins:
                st.warning("এই keyword-এ কোনো প্লাগইন পাওয়া যায়নি। অন্য keyword চেষ্টা করুন।")
            else:
                df = plugins_to_df(plugins)
                df = df.sort_values("Active Installs", ascending=False).reset_index(drop=True)

                total_installs_sample = df["Active Installs"].sum()
                top3 = df.head(3)
                top10 = df.head(10)
                top3_installs = top3["Active Installs"].sum()
                top3_share = (top3_installs / total_installs_sample * 100) if total_installs_sample > 0 else 0
                avg_rating_top10 = top10["Rating (%)"].replace(0, pd.NA).mean()
                stale_top10 = top10[top10["আপডেট না হওয়া দিন"] > 365]
                stale_pct = (len(stale_top10) / len(top10) * 100) if len(top10) > 0 else 0
                zero_install_count = (df["Active Installs"] == 0).sum()

                # --- সারাংশ মেট্রিক্স ---
                st.markdown("### সারসংক্ষেপ")
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("মোট মিলে যাওয়া প্লাগইন", f"{total_matching:,}")
                c2.metric("Sample-এ মোট Active Installs", f"{int(total_installs_sample):,}")
                c3.metric("শীর্ষ ৩ প্লাগইনের দখল", f"{top3_share:.0f}%")
                c4.metric("শীর্ষ ১০-এর গড় Rating", f"{avg_rating_top10:.0f}%" if pd.notna(avg_rating_top10) else "N/A")

                if total_matching > TOTAL_DIRECTORY_WARNING_THRESHOLD:
                    st.warning(
                        f"⚠️ {total_matching:,} — এই সংখ্যা পুরো WordPress ডিরেক্টরির কাছাকাছি। "
                        f"সম্ভবত keyword-টা খুব সাধারণ (broad), অথবা কোনো নির্দিষ্ট plugin-এ মিলছে না। "
                        f"আরও নির্দিষ্ট (specific) কীওয়ার্ড দিয়ে আবার চেষ্টা করুন।"
                    )

                # --- মার্কেট বিশ্লেষণ (narrative) ---
                st.markdown("### 🧭 বিশ্লেষণ ও সিদ্ধান্ত")
                verdicts = []

                # ১. প্রতিযোগিতার ঘনত্ব (concentration)
                if total_installs_sample == 0:
                    verdicts.append(("ℹ️", "এই niche-এ তেমন প্রতিষ্ঠিত প্লাগইন নেই (active installs প্রায় শূন্য) — "
                                            "হয় সম্পূর্ণ নতুন/অচেনা niche, নয়তো প্রকৃত চাহিদা কম। আরও যাচাই করুন।"))
                elif top3_share >= 70:
                    verdicts.append(("🔴", f"বাজার **কয়েকটা বড় প্লাগইনের দখলে** (শীর্ষ ৩ মিলিয়ে {top3_share:.0f}% installs)। "
                                            f"সরাসরি প্রতিযোগিতা করে নতুন জেনেরিক প্লাগইন দিয়ে ভালো করা কঠিন হবে — "
                                            f"বরং তাদের কোনো দুর্বলতা (নিচের quality/staleness পয়েন্ট দেখুন) খুঁজে সেই ফাঁকে ঢুকতে হবে।"))
                elif top3_share <= 35:
                    verdicts.append(("🟢", f"বাজার **ছড়িয়ে আছে** (শীর্ষ ৩ মিলিয়ে মাত্র {top3_share:.0f}% installs) — "
                                            f"কোনো একটা প্লাগইন একচেটিয়া দখল করে নেই। ভালোভাবে execute করা একটা নতুন "
                                            f"প্লাগইনের এখানে জায়গা করে নেওয়ার সুযোগ তুলনামূলক বেশি।"))
                else:
                    verdicts.append(("🟡", f"বাজার মাঝারি-প্রতিযোগিতামূলক (শীর্ষ ৩ মিলিয়ে {top3_share:.0f}% installs) — "
                                            f"সুযোগ আছে, তবে একটা স্পষ্ট differentiation (আলাদা বৈশিষ্ট্য) দরকার হবে।"))

                # ২. Quality gap (rating)
                if pd.notna(avg_rating_top10):
                    if avg_rating_top10 < 85:
                        verdicts.append(("🟢", f"শীর্ষ প্লাগইনগুলোর গড় rating তুলনামূলক কম ({avg_rating_top10:.0f}%) — "
                                                f"এটা একটা **quality gap** নির্দেশ করে। ভালো UX/support সহ একটা প্লাগইন "
                                                f"বানালে ইউজার সহজেই সরে আসতে পারে।"))
                    elif avg_rating_top10 >= 95:
                        verdicts.append(("🔴", f"শীর্ষ প্লাগইনগুলোর rating খুব ভালো ({avg_rating_top10:.0f}%) — "
                                                f"ইউজাররা সন্তুষ্ট, তাই শুধু 'আরেকটা ভালো প্লাগইন' দিয়ে জেতা কঠিন হবে। "
                                                f"নতুন কিছু (নতুন ফিচার/নিশ) দরকার।"))

                # ৩. Staleness (abandoned plugin signal)
                if stale_pct >= 40:
                    verdicts.append(("🟢", f"শীর্ষ ১০-এর মধ্যে {stale_pct:.0f}% প্লাগইন ১ বছরের বেশি সময় ধরে আপডেট হয়নি — "
                                            f"এগুলো **অবহেলিত/abandoned** হতে পারে (নিচের তালিকায় 'আপডেট না হওয়া দিন' কলাম দেখুন)। "
                                            f"এই ইউজারদের একটা active, নিয়মিত-আপডেট-হওয়া বিকল্প দিয়ে টানার সুযোগ আছে।"))
                elif stale_pct == 0:
                    verdicts.append(("🟡", "শীর্ষ ১০-এর সব প্লাগইনই সক্রিয়ভাবে maintain হচ্ছে — প্রতিযোগীরা alert আছে।"))

                for icon, text in verdicts:
                    st.markdown(f"{icon} {text}")

                # --- বিস্তারিত টেবিল ---
                st.markdown("### শীর্ষ প্লাগইনগুলো (বিস্তারিত)")
                display_df = df.head(20)[
                    ["নাম", "Slug", "Active Installs", "Rating (%)", "মোট Rating সংখ্যা",
                     "মোট ডাউনলোড", "সর্বশেষ আপডেট", "আপডেট না হওয়া দিন", "সংক্ষিপ্ত বিবরণ"]
                ]
                st.dataframe(display_df, use_container_width=True, hide_index=True)

                # --- চার্ট: installs distribution ---
                fig = px.bar(
                    df.head(15), x="নাম", y="Active Installs",
                    title="শীর্ষ ১৫ প্লাগইনের Active Installs তুলনা",
                    color="Rating (%)", color_continuous_scale="RdYlGn"
                )
                fig.update_layout(xaxis_tickangle=-40, height=450)
                st.plotly_chart(fig, use_container_width=True)

                csv = df.to_csv(index=False).encode("utf-8-sig")
                st.download_button("⬇️ সম্পূর্ণ sample CSV ডাউনলোড করুন", csv,
                                    f"niche_analysis_{niche_keyword.strip().replace(' ', '_')}.csv", "text/csv")

                with st.expander("এই বিশ্লেষণ কীভাবে পড়বেন / সীমাবদ্ধতা"):
                    st.markdown("""
- **শীর্ষ ৩-এর দখল (concentration)** — এটা কম হলে বাজার fragmented, নতুন প্লাগইনের সুযোগ বেশি।
- **গড় Rating** — কম হলে existing সমাধানগুলো নিয়ে ইউজাররা অসন্তুষ্ট, এটাই সবচেয়ে শক্তিশালী সংকেত।
- **আপডেট না হওয়া দিন** — ৩৬৫+ দিন মানে সম্ভবত abandoned; তাদের ইউজাররা বিকল্প খুঁজছে হতে পারে।
- **সীমাবদ্ধতা:** এটা শুধু WordPress.org-এর ডেটার উপর ভিত্তি করে একটা প্রাথমিক সংকেত (signal),
  চূড়ান্ত সিদ্ধান্ত না। প্রকৃত bought-plugin market (CodeCanyon, direct-sale SaaS-style plugins)
  এখানে ধরা পড়ে না, কারণ সেগুলো WordPress.org repository-তে নাও থাকতে পারে।
  ছোট পরিসরে (৩-৫টা keyword) manual ভাবে প্লাগইনগুলোর review/support forum পড়ে যাচাই করাটাও জরুরি।
                    """)

# ---- TAB: SEARCH / LIST ----
with tab_search:
    st.subheader("Keyword বা Tag দিয়ে প্লাগইন তালিকা")
    st.info(
        "💡 **Keyword** (full-text search) বেশিরভাগ ক্ষেত্রে বেশি নির্ভরযোগ্য। "
        "**Tag** শুধুমাত্র exact tag-slug এর সাথে মেলে (যেমন 'woocommerce', সাধারণ শব্দ যেমন "
        "'amazon' বা 'admin' tag হিসেবে নাও থাকতে পারে) — না মিললে ফলাফল ফাঁকা বা অস্বাভাবিক বড় আসতে পারে।"
    )

    col1, col2, col3 = st.columns(3)
    with col1:
        mode_label = st.radio("খোঁজার ধরন", ["Keyword (recommended)", "Tag (exact match)"], horizontal=False)
        mode = "search" if mode_label.startswith("Keyword") else "tag"
    with col2:
        query_value = st.text_input("লিখুন", key="search_query")
    with col3:
        sort_by = st.selectbox("সাজান", ["Active Installs", "Rating (%)", "মোট ডাউনলোড", "সর্বশেষ আপডেট"])

    per_page = st.slider("কতগুলো ফলাফল আনবে", 10, 100, 50, step=10, key="search_per_page")

    if st.button("🔎 খুঁজুন", type="primary", key="search_btn"):
        if not query_value.strip():
            st.warning("কিছু একটা লিখুন।")
        else:
            with st.spinner("আনা হচ্ছে..."):
                try:
                    result = fetch_plugins_page(mode, query_value.strip(), per_page=per_page)
                except Exception as e:
                    st.error(f"API request ব্যর্থ: {e}")
                    result = None

            if result:
                info = result.get("info", {})
                plugins = result.get("plugins", [])
                total_found = info.get("results", len(plugins))

                if total_found > TOTAL_DIRECTORY_WARNING_THRESHOLD:
                    st.warning(
                        f"⚠️ {total_found:,}টা ফলাফল — এটা প্রায় পুরো ডিরেক্টরির সমান। "
                        f"'{query_value}' সম্ভবত একটা বৈধ tag/keyword হিসেবে match করেনি। "
                        f"Keyword mode ব্যবহার করে দেখুন, অথবা আরও নির্দিষ্ট শব্দ ব্যবহার করুন।"
                    )
                else:
                    st.success(f"মোট {total_found:,}টা প্লাগইন পাওয়া গেছে — এখানে {len(plugins)}টা দেখানো হচ্ছে।")

                df = plugins_to_df(plugins)
                if not df.empty:
                    df = df.sort_values(sort_by, ascending=(sort_by == "সর্বশেষ আপডেট"))
                    st.dataframe(
                        df.drop(columns=["সর্বশেষ আপডেট_dt"]), use_container_width=True, hide_index=True
                    )
                    csv = df.to_csv(index=False).encode("utf-8-sig")
                    st.download_button("⬇️ CSV ডাউনলোড করুন", csv, "wp_plugins_search.csv", "text/csv")

# ---- TAB: PLUGIN DETAIL + DOWNLOAD TREND ----
with tab_detail:
    st.subheader("একটা নির্দিষ্ট প্লাগইনের বিস্তারিত তথ্য")
    slug_input = st.text_input(
        "প্লাগইনের slug লিখুন (URL থেকে পাবেন, যেমন wordpress.org/plugins/**akismet**/)",
        key="slug_detail"
    )
    days = st.slider("কতদিনের ডাউনলোড history দেখাবেন", 30, 365, 180, step=30)

    if st.button("📥 তথ্য আনুন", type="primary", key="detail_btn"):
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
                installs = info.get("active_installs")
                c1.metric("Active Installs", f"{installs:,}" if isinstance(installs, int) else "N/A")
                downloaded = info.get("downloaded")
                c2.metric("মোট ডাউনলোড (all-time)", f"{downloaded:,}" if isinstance(downloaded, int) else "N/A")
                c3.metric("Rating", f"{info.get('rating', 'N/A')}%")
                c4.metric("মোট রিভিউ", info.get("num_ratings", "N/A"))

                st.write(f"**তৈরি হয়েছিল (added):** {info.get('added', 'N/A')}")
                st.write(f"**সর্বশেষ আপডেট:** {info.get('last_updated', 'N/A')}")
                st.write(f"**বর্তমান ভার্সন:** {info.get('version', 'N/A')}")
                if info.get("tags"):
                    tag_vals = info["tags"].values() if isinstance(info["tags"], dict) else info["tags"]
                    st.write("**ট্যাগ:**", ", ".join(tag_vals))
            elif info and "error" in info:
                st.error(f"প্লাগইন পাওয়া যায়নি: {info.get('error')}")

            if history and isinstance(history, dict) and history:
                hist_df = pd.DataFrame([{"তারিখ": d, "ডাউনলোড": int(v)} for d, v in history.items()])
                hist_df["তারিখ"] = pd.to_datetime(hist_df["তারিখ"])
                hist_df = hist_df.sort_values("তারিখ")

                fig = go.Figure()
                fig.add_trace(go.Scatter(x=hist_df["তারিখ"], y=hist_df["ডাউনলোড"],
                                          mode="lines", fill="tozeroy", name="দৈনিক ডাউনলোড"))
                fig.update_layout(title=f"'{slug_input}' — গত {days} দিনের দৈনিক ডাউনলোড",
                                   xaxis_title="তারিখ", yaxis_title="ডাউনলোড সংখ্যা", height=420)
                st.plotly_chart(fig, use_container_width=True)

                if len(hist_df) >= 14:
                    recent_avg = hist_df.tail(7)["ডাউনলোড"].mean()
                    previous_avg = hist_df.iloc[-14:-7]["ডাউনলোড"].mean()
                    if previous_avg > 0:
                        pct_change = ((recent_avg - previous_avg) / previous_avg) * 100
                        if pct_change > 5:
                            st.success(f"📈 ডাউনলোড ট্রেন্ড **বৃদ্ধি পাচ্ছে** ({pct_change:+.1f}%)")
                        elif pct_change < -5:
                            st.error(f"📉 ডাউনলোড ট্রেন্ড **কমছে** ({pct_change:.1f}%)")
                        else:
                            st.info(f"➡️ ডাউনলোড মোটামুটি **স্থিতিশীল** ({pct_change:+.1f}%)")

                csv2 = hist_df.to_csv(index=False).encode("utf-8-sig")
                st.download_button("⬇️ ডাউনলোড history CSV", csv2, f"{slug_input}_downloads.csv", "text/csv")
            elif history is not None:
                st.warning("এই slug-এর জন্য কোনো download history পাওয়া যায়নি।")

# ---- TAB: HOT TAGS ----
with tab_tags:
    st.subheader("জনপ্রিয় ট্যাগ (Hot Tags)")
    st.caption("Official 'category' না — কিন্তু কোন বিষয়ে বেশি আগ্রহ আছে তার একটা সংকেত।")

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
    "এবং api.wordpress.org/stats/plugin/1.0/downloads.php — WordPress.org-এর নিজস্ব public API।"
)
