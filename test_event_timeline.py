if __name__ == "__main__":
    from event_timeline import EventTimeline

    timeline = EventTimeline()

    timeline.load_exam_report(
        "reports/exam_report_20261225_230144_968276.csv"
    )

    timeline.load_phone_report(
        "reports/phone_observations_20261225_230144.csv"
    )

    timeline.display_timeline()

    timeline.generate_report()