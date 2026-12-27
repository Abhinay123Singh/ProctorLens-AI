if __name__ == "__main__":
    from report_generator import ReportGenerator

    # Dummy exam events for testing
    events = [
        {
            "event": "No Face",
            "duration": 5.02,
            "time": "19:12:48"
        },
        {
            "event": "Head Deviation",
            "duration": 3.04,
            "time": "19:13:28"
        },
        {
            "event": "Head Deviation",
            "duration": 3.09,
            "time": "19:13:49"
        }
    ]

    # Create object
    report = ReportGenerator()

    # Generate CSV report
    report.generate_report(events)