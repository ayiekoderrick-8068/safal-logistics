// Shows LogiTrack push notifications. No caching or offline behaviour.
self.addEventListener('push', (event) => {
  const data = event.data ? event.data.json() : {}
  event.waitUntil(
    self.registration.showNotification(data.title || 'LogiTrack', {
      body: data.body,
      icon: '/icon-192.png',
      data: { url: data.url },
    }),
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  // Only ever open pages of this app.
  const url = String(event.notification.data?.url || '')
  const path = url.startsWith('/') && !url.startsWith('//') ? url : '/alerts'
  event.waitUntil(self.clients.openWindow(path))
})
