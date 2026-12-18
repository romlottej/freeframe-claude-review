# Runner stage of FreeFrame's apps/web/Dockerfile.prod, fed with a build made on the laptop.
FROM node:24-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
RUN addgroup --system --gid 1001 nodejs && adduser --system --uid 1001 nextjs
COPY public ./public
COPY --chown=nextjs:nodejs . ./
COPY docker-entrypoint.sh /usr/local/bin/ff-web-entrypoint
RUN chmod 0755 /usr/local/bin/ff-web-entrypoint
USER nextjs
EXPOSE 3000
ENTRYPOINT ["/usr/local/bin/ff-web-entrypoint"]
CMD ["node", "server.js"]
