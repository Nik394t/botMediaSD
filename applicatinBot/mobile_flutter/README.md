# mobile_flutter

Cross-platform mobile client for applicatinBot (iOS + Android).

## Run

1. Install Flutter SDK.
2. Run:

```bash
flutter pub get
flutter run --dart-define=BACKEND_URL=http://localhost:8080 --dart-define=BACKEND_API_KEY=change-me --dart-define=ACTING_USER_ID=123456
```

## Scope in this scaffold

- Modern shell UI with tab navigation
- Dashboard with backend health and cloud users metric
- Module screens prepared for:
  - Rotation and service flow
  - Team and birthdays
  - Communication and admin inbox
  - Settings and policies
