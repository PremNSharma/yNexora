# Atlas queue worker

The worker consumes payment events from Orion Gateway. Delivery is at least once.
Store the event ID before acknowledging a successful payment.
# Failure handling

The worker retries transient failures five times before moving an event to the dead-letter queue.
Operators must check the payment ledger before replaying an event.
Deduplication records expire after 48 hours.
