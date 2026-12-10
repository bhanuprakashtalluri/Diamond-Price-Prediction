#!/bin/bash
# Quick start commands for Diamond Price Prediction app

echo "Diamond Price Prediction - Quick Commands"
echo "=========================================="
echo ""

# Check if running
check_running() {
    lsof -i :3005 >/dev/null 2>&1
    if [ $? -eq 0 ]; then
        echo "✅ Flask is running on port 3005"
        return 0
    else
        echo "❌ Flask is NOT running"
        return 1
    fi
}

# Start the app
start() {
    echo "Starting Flask on port 3005..."
    cd "$(dirname "$0")"
    FLASK_APP=app.py FLASK_ENV=development flask run --port=3005 &
    sleep 2
    check_running
}

# Stop the app
stop() {
    echo "Stopping Flask..."
    PID=$(lsof -t -i:3005)
    if [ -n "$PID" ]; then
        kill $PID
        sleep 1
        echo "✅ Flask stopped"
    else
        echo "❌ No Flask process found on port 3005"
    fi
}

# Show logs
logs() {
    tail -f /tmp/flask.log
}

# Run tests
test() {
    cd "$(dirname "$0")"
    python3 -m pytest tests/ -v
}

# Commands
case "$1" in
    start)
        start
        ;;
    stop)
        stop
        ;;
    restart)
        stop
        sleep 1
        start
        ;;
    status)
        check_running
        ;;
    logs)
        logs
        ;;
    test)
        test
        ;;
    *)
        cat << 'HELP'
Usage: ./run.sh [command]

Commands:
  start       - Start Flask development server on port 3005
  stop        - Stop Flask server
  restart     - Restart Flask server
  status      - Check if Flask is running
  logs        - Show Flask logs (Ctrl+C to exit)
  test        - Run test suite

Examples:
  ./run.sh start      # Start the app
  ./run.sh logs       # View logs in real-time
  ./run.sh stop       # Stop the app
  ./run.sh restart    # Restart the app

For production deployment to Vercel:
  pip install -r requirements-prod.txt
  gunicorn wsgi:app --bind 0.0.0.0:3005
HELP
        ;;
esac
