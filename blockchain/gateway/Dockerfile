FROM golang:1.22-alpine AS build
WORKDIR /src
COPY go.mod ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 go build -o /out/fabric-gateway .

FROM alpine:3.20
RUN adduser -D -H gateway
RUN mkdir -p /data && chown gateway:gateway /data
COPY --from=build /out/fabric-gateway /usr/local/bin/fabric-gateway
USER gateway
VOLUME ["/data"]
EXPOSE 8081
ENTRYPOINT ["/usr/local/bin/fabric-gateway"]
