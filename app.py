    # Original logout behavior preserved.
    if st.button("🚪 Logout", use_container_width=True, key="sidebar_logout"):
        unregister_usage_session()
        st.session_state.clear()
        st.rerun()

    st.markdown(
        '<div class="sugam-footer">Sugam Dashboard · v1.0</div>',
        unsafe_allow_html=True,
    )

# Live usage heartbeat / page-open tracking (memory only)
# ==========================================================
if menu == "📄 Reports" and st.session_state.get("selected_report"):
    _current_usage_page = f"📄 Reports › {st.session_state.get('selected_report')}"
else:
    _current_usage_page = menu

track_usage(_current_usage_page, count_open=True)


if menu == "🏠 Business Overview":
    show_overview()

elif menu == "📦 Stock Operations":
    show_stock_operations()

elif menu == "💹 P&L Dashboard":
    show_pnl_dashboard()

elif menu == "💰 Net Profit Dashboard":
    show_net_profit_dashboard()

elif menu == "📊 Comparison":
    show_comparison()

elif menu == "📦 Tariff Rate Dashboard":
    show_tariff_rate_dashboard()

elif menu == "📈 Outstanding Analysis":
    show_OutstandingAnalysis()

elif menu == "👥 Customer Analysis":
    show_CustomerAnalysis()

elif menu == "🧭 NBD Customer Analysis":
    show_NBDAnalysis()

elif menu == "🚚 Bidding Analysis":
    show_bidding_analysis()

elif menu == "🛣️ Vendor Route":
    show_vendor_route()

elif menu == "👥 HR Analysis":
    hr_dashboard_file = Path(__file__).resolve().parent / "pages" / "Home" / "HR_Analysis.py"
    if hr_dashboard_file.is_file():
        runpy.run_path(str(hr_dashboard_file), run_name="hr_analysis_dashboard")
    else:
        st.error(f"HR dashboard file not found: {hr_dashboard_file}")

elif menu == "📅 Monthly Trend EDD":
    show_monthly_trend_edd()

elif menu == "🚛 Service Analysis":
    show_service_level()

elif menu == "📊 Usage Analytics":
    if role.lower() == "admin":
        show_usage_analytics()
    else:
        st.error("You do not have access to Usage Analytics.")

elif menu == "🛠️ User Management":
    show_UserManagement()

elif menu == EMPLOYEE_RIGHTS_MENU:
    show_employee_rights()

elif menu == "📄 Reports":

    selected = st.session_state.get("selected_report")

    if selected is None:
        st.info("Please select a report from the sidebar.")

    elif selected not in allowed_reports:
        # Defense-in-depth: covers the case where role changed after a report was already selected
        st.error("You don't have access to this report.")
        st.session_state["selected_report"] = None

    else:
        report_found = False

        for department, reports in REPORTS_VISIBLE.items():
            if selected in reports:
                reports[selected]()
                report_found = True
                break

        if not report_found:
            st.error("Selected report not found.")
