if __name__ == "__main__":
    import time
    from exam_monitor import ExamMonitor

    monitor = ExamMonitor()

    print("Exam Monitor Testing Started")

    # Test 1: Normal condition
    print("\nTesting Normal Condition")

    print(monitor.monitor(
        "Looking Forward", "Gaze Center", 1
    ))

    # Test 2: Head deviation
    print("\nTesting Head Deviation")

    for i in range(5):

        print(monitor.monitor(
            "Looking Right", "Gaze Uncertain", 1
        ))

        time.sleep(1)

    # Test 3: No face
    print("\nTesting No Face")

    for i in range(7):

        print(monitor.monitor(
            "No Face Detected", "Gaze Unavailable", 0
        ))

        time.sleep(1)

    # Final result
    print("\nTotal Warnings:", monitor.warning_count)

    print("Review Required:", monitor.review_required())

    print("Recorded Events:", monitor.events)