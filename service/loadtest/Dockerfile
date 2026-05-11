FROM grafana/k6:latest

# Copy the test script
COPY loadtest/k6-script.js /scripts/k6-script.js

# Copy the sample snippets data
COPY src/test/resources/sample_snippets.json /scripts/sample_snippets.json

WORKDIR /scripts

# Default command to run the test
ENTRYPOINT ["k6", "run"]
CMD ["/scripts/k6-script.js"]
