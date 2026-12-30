FROM alpine:3.18 AS builder

RUN apk add --no-cache gcc musl-dev mosquitto-dev

WORKDIR /build
COPY broker/plugins/rate-limit/rate_limit.c .

RUN gcc -shared -fPIC -O2 -Wall -Wextra \
    -o rate_limit.so rate_limit.c \
    -lpthread

FROM eclipse-mosquitto:2.0.18

COPY --from=builder /build/rate_limit.so \
    /mosquitto/plugins/rate_limit.so
