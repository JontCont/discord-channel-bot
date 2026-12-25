import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Check,
  Clock,
  ExternalLink,
  Eye,
  Loader2,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Rss,
  Trash2,
  X,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  createRssFeed,
  deleteRssFeed,
  listRssFeeds,
  previewRssFeed,
  triggerRssFeed,
  updateRssFeed,
  type EmbedImageMode,
  type EmbedLayout,
  type GuildTextChannel,
  type RssFeedItem,
  type RssFeedRule,
  type RssFeedRuleInput,
} from '../api'

type RssFeedsManagerProps = {
  guildId: string
  channels: GuildTextChannel[]
  channelsLoading: boolean
  moduleEnabled: boolean
}

type RuleFormState = {
  name: string
  feed_url: string
  channel_id: string
  enabled: boolean
  schedule_type: 'daily' | 'interval'
  schedule_time: string
  interval_minutes: string
  max_items: string
  embed_title: string
  embed_color: string
  embed_layout: EmbedLayout
  embed_image_mode: EmbedImageMode
  embed_summary_length: string
  embed_show_footer: boolean
}

const DEFAULT_COLOR = '#5865F2'
const HEX_COLOR_RE = /^#[0-9A-Fa-f]{6}$/
const TIME_RE = /^([01]\d|2[0-3]):([0-5]\d)$/
const SUMMARY_PRESETS = [0, 100, 150, 300] as const

function emptyFormState(defaultChannelId = ''): RuleFormState {
  return {
    name: '',
    feed_url: '',
    channel_id: defaultChannelId,
    enabled: true,
    schedule_type: 'daily',
    schedule_time: '08:00',
    interval_minutes: '60',
    max_items: '5',
    embed_title: '',
    embed_color: DEFAULT_COLOR,
    embed_layout: 'cards',
    embed_image_mode: 'thumbnail',
    embed_summary_length: '150',
    embed_show_footer: true,
  }
}

function ruleToFormState(rule: RssFeedRule): RuleFormState {
  return {
    name: rule.name,
    feed_url: rule.feed_url,
    channel_id: rule.channel_id,
    enabled: rule.enabled,
    schedule_type: rule.schedule_type,
    schedule_time: rule.schedule_time,
    interval_minutes: String(rule.interval_minutes),
    max_items: String(rule.max_items),
    embed_title: rule.embed_title,
    embed_color: rule.embed_color || DEFAULT_COLOR,
    embed_layout: rule.embed_layout ?? 'cards',
    embed_image_mode: rule.embed_image_mode ?? 'thumbnail',
    embed_summary_length: String(rule.embed_summary_length ?? 150),
    embed_show_footer: rule.embed_show_footer ?? true,
  }
}

function sliceSummary(text: string, maxLength: number): string {
  const normalized = text.replace(/\s+/g, ' ').trim()
  if (maxLength <= 0 || !normalized) return ''
  if (normalized.length <= maxLength) return normalized
  return `${normalized.slice(0, maxLength).trimEnd()}...`
}

type DiscordEmbedPreviewProps = {
  items: RssFeedItem[]
  header: string
  accentColor: string
  layout: EmbedLayout
  imageMode: EmbedImageMode
  summaryLength: number
  showFooter: boolean
  moreTitle: string
}

function DiscordEmbedPreview({
  items,
  header,
  accentColor,
  layout,
  imageMode,
  summaryLength,
  showFooter,
  moreTitle,
}: DiscordEmbedPreviewProps) {
  const renderImage = (imageUrl: string | null | undefined, alt: string, variant: 'thumb' | 'banner') => {
    if (!imageUrl || imageMode === 'none') return null
    return (
      <img
        src={imageUrl}
        alt={alt}
        className={variant === 'banner' ? 'rss-discord-banner' : 'rss-discord-thumb'}
        onError={(e) => {
          e.currentTarget.style.display = 'none'
        }}
      />
    )
  }

  if (layout === 'compact_list') {
    const firstImage = items.find((item) => item.image_url)?.image_url
    return (
      <div className="rss-discord-stage">
        <article className="rss-discord-embed" style={{ borderLeftColor: accentColor }}>
          <div className="rss-discord-embed-grid">
            <div className="rss-discord-embed-main">
              <div className="rss-discord-embed-title is-static">{header}</div>
              <ul className="rss-discord-bullet-list">
                {items.map((item, idx) => {
                  const snippet = sliceSummary(item.summary, summaryLength)
                  return (
                    <li key={`${item.link}-${idx}`}>
                      <a href={item.link} target="_blank" rel="noreferrer" className="rss-discord-inline-link">
                        {item.title}
                      </a>
                      {showFooter && item.published && (
                        <span className="rss-discord-inline-date"> ({item.published})</span>
                      )}
                      {snippet && <p className="rss-discord-inline-summary">{snippet}</p>}
                    </li>
                  )
                })}
              </ul>
            </div>
            {imageMode === 'thumbnail' && renderImage(firstImage, header, 'thumb')}
          </div>
          {imageMode === 'banner' && renderImage(firstImage, header, 'banner')}
          {showFooter && <div className="rss-discord-footer">{header}</div>}
        </article>
      </div>
    )
  }

  if (layout === 'headline') {
    const headline = items[0]!
    const rest = items.slice(1)
    const headlineSummary = sliceSummary(headline.summary, summaryLength)
    const listSummaryLimit = summaryLength > 0 ? Math.min(summaryLength, 100) : 0
    return (
      <div className="rss-discord-stage">
        <article className="rss-discord-embed" style={{ borderLeftColor: accentColor }}>
          <div className="rss-discord-embed-grid">
            <div className="rss-discord-embed-main">
              <div className="rss-discord-author">{header}</div>
              <a href={headline.link} target="_blank" rel="noreferrer" className="rss-discord-embed-title">
                <span>{headline.title}</span>
                <ExternalLink aria-hidden="true" />
              </a>
              {headlineSummary && <p className="rss-discord-description">{headlineSummary}</p>}
            </div>
            {imageMode === 'thumbnail' && renderImage(headline.image_url, headline.title, 'thumb')}
          </div>
          {imageMode === 'banner' && renderImage(headline.image_url, headline.title, 'banner')}
          {showFooter && (
            <div className="rss-discord-footer">
              {headline.published ? `${header} • ${headline.published}` : header}
            </div>
          )}
        </article>

        {rest.length > 0 && (
          <article className="rss-discord-embed" style={{ borderLeftColor: accentColor }}>
            <div className="rss-discord-embed-title is-static">{moreTitle}</div>
            <ul className="rss-discord-bullet-list">
              {rest.map((item, idx) => {
                const snippet = sliceSummary(item.summary, listSummaryLimit)
                return (
                  <li key={`${item.link}-${idx}`}>
                    <a href={item.link} target="_blank" rel="noreferrer" className="rss-discord-inline-link">
                      {item.title}
                    </a>
                    {snippet && <p className="rss-discord-inline-summary">{snippet}</p>}
                  </li>
                )
              })}
            </ul>
            {showFooter && <div className="rss-discord-footer">{header}</div>}
          </article>
        )}
      </div>
    )
  }

  return (
    <div className="rss-discord-stage">
      {items.map((item, idx) => {
        const summary = sliceSummary(item.summary, summaryLength)
        return (
          <article
            key={`${item.link}-${idx}`}
            className="rss-discord-embed"
            style={{ borderLeftColor: accentColor }}
          >
            <div className="rss-discord-embed-grid">
              <div className="rss-discord-embed-main">
                {idx === 0 && <div className="rss-discord-author">{header}</div>}
                <a href={item.link} target="_blank" rel="noreferrer" className="rss-discord-embed-title">
                  <span>{item.title}</span>
                  <ExternalLink aria-hidden="true" />
                </a>
                {summary && <p className="rss-discord-description">{summary}</p>}
              </div>
              {imageMode === 'thumbnail' && renderImage(item.image_url, item.title, 'thumb')}
            </div>
            {imageMode === 'banner' && renderImage(item.image_url, item.title, 'banner')}
            {showFooter && (
              <div className="rss-discord-footer">
                {item.published ? `${header} • ${item.published}` : header}
              </div>
            )}
          </article>
        )
      })}
    </div>
  )
}

function isValidHttpUrl(raw: string): boolean {
  try {
    const parsed = new URL(raw.trim())
    return parsed.protocol === 'http:' || parsed.protocol === 'https:'
  } catch {
    return false
  }
}

function formatTimestamp(iso: string | null | undefined, fallback: string): string {
  if (!iso) return fallback
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString()
}

export function RssFeedsManager({
  guildId,
  channels,
  channelsLoading,
  moduleEnabled,
}: RssFeedsManagerProps) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const defaultChannelId = channels[0]?.id ?? ''

  const [editingRuleId, setEditingRuleId] = useState<number | null>(null)
  const [formState, setFormState] = useState<RuleFormState>(() => emptyFormState(defaultChannelId))
  const [formError, setFormError] = useState<string | null>(null)
  const [previewItems, setPreviewItems] = useState<RssFeedItem[] | null>(null)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null)
  const [forceByRule, setForceByRule] = useState<Record<number, boolean>>({})
  const [triggeringId, setTriggeringId] = useState<number | null>(null)
  const [togglingId, setTogglingId] = useState<number | null>(null)
  const [triggerFeedback, setTriggerFeedback] = useState<{
    ruleId: number
    message: string
    isError: boolean
  } | null>(null)

  useEffect(() => {
    if (!formState.channel_id && defaultChannelId && editingRuleId === null) {
      setFormState((prev) => ({ ...prev, channel_id: defaultChannelId }))
    }
  }, [defaultChannelId, editingRuleId, formState.channel_id])

  const rulesQuery = useQuery({
    queryKey: ['guild-rss-feeds', guildId],
    queryFn: () => listRssFeeds(guildId),
  })

  const saveMutation = useMutation({
    mutationFn: async ({
      ruleId,
      payload,
    }: {
      ruleId: number | null
      payload: RssFeedRuleInput
    }) => {
      if (ruleId !== null) {
        return updateRssFeed(guildId, ruleId, payload)
      }
      return createRssFeed(guildId, payload)
    },
    onSuccess: (savedRule, variables) => {
      queryClient.setQueryData<RssFeedRule[]>(['guild-rss-feeds', guildId], (prev = []) => {
        if (variables.ruleId !== null) {
          return prev.map((item) => (item.id === savedRule.id ? savedRule : item))
        }
        return [...prev, savedRule]
      })
      setEditingRuleId(null)
      setFormState(emptyFormState(defaultChannelId))
      setFormError(null)
    },
    onError: (err) => {
      setFormError(err.message)
    },
  })

  const toggleMutation = useMutation({
    mutationFn: async ({ ruleId, enabled }: { ruleId: number; enabled: boolean }) => {
      setTogglingId(ruleId)
      try {
        return await updateRssFeed(guildId, ruleId, { enabled })
      } finally {
        setTogglingId(null)
      }
    },
    onSuccess: (savedRule) => {
      queryClient.setQueryData<RssFeedRule[]>(['guild-rss-feeds', guildId], (prev = []) =>
        prev.map((item) => (item.id === savedRule.id ? savedRule : item)),
      )
    },
  })

  const deleteMutation = useMutation({
    mutationFn: async (ruleId: number) => {
      await deleteRssFeed(guildId, ruleId)
      return ruleId
    },
    onSuccess: (deletedId) => {
      queryClient.setQueryData<RssFeedRule[]>(['guild-rss-feeds', guildId], (prev = []) =>
        prev.filter((item) => item.id !== deletedId),
      )
      if (editingRuleId === deletedId) {
        setEditingRuleId(null)
        setFormState(emptyFormState(defaultChannelId))
      }
      setConfirmDeleteId(null)
    },
  })

  const previewMutation = useMutation({
    mutationFn: (payload: { feed_url: string; max_items: number }) =>
      previewRssFeed(guildId, payload),
    onSuccess: (items) => {
      setPreviewError(null)
      setPreviewItems(items)
    },
    onError: (err) => {
      setPreviewItems(null)
      setPreviewError(err.message)
    },
  })

  const triggerMutation = useMutation({
    mutationFn: async ({ ruleId, force }: { ruleId: number; force: boolean }) => {
      setTriggeringId(ruleId)
      try {
        return await triggerRssFeed(guildId, ruleId, { force })
      } finally {
        setTriggeringId(null)
      }
    },
    onSuccess: (result) => {
      queryClient.setQueryData<RssFeedRule[]>(['guild-rss-feeds', guildId], (prev = []) =>
        prev.map((item) => (item.id === result.rule.id ? result.rule : item)),
      )
      setTriggerFeedback({
        ruleId: result.rule.id,
        message:
          result.posted_count > 0
            ? t('settings.rssFeeds.list.triggeredPosted', { count: result.posted_count })
            : t('settings.rssFeeds.list.triggeredEmpty'),
        isError: false,
      })
    },
    onError: (err, variables) => {
      setTriggerFeedback({
        ruleId: variables.ruleId,
        message: err.message,
        isError: true,
      })
    },
  })

  const validateMaxItems = (): number | null => {
    const parsed = Number(formState.max_items)
    if (!Number.isInteger(parsed) || parsed < 1 || parsed > 10) {
      return null
    }
    return parsed
  }

  const handlePreview = () => {
    setPreviewError(null)
    if (!isValidHttpUrl(formState.feed_url)) {
      setPreviewError(t('settings.rssFeeds.validation.urlInvalid'))
      return
    }
    const maxItems = validateMaxItems()
    if (maxItems === null) {
      setPreviewError(t('settings.rssFeeds.validation.maxItemsInvalid'))
      return
    }
    previewMutation.mutate({
      feed_url: formState.feed_url.trim(),
      max_items: maxItems,
    })
  }

  const handleSubmit = () => {
    setFormError(null)
    const name = formState.name.trim()
    if (!name || name.length > 80) {
      setFormError(t('settings.rssFeeds.validation.nameRequired'))
      return
    }
    if (!isValidHttpUrl(formState.feed_url)) {
      setFormError(t('settings.rssFeeds.validation.urlInvalid'))
      return
    }
    if (!formState.channel_id.trim()) {
      setFormError(t('settings.rssFeeds.validation.channelRequired'))
      return
    }
    if (formState.schedule_type === 'daily' && !TIME_RE.test(formState.schedule_time.trim())) {
      setFormError(t('settings.rssFeeds.validation.scheduleTimeInvalid'))
      return
    }
    const intervalMinutes = Number(formState.interval_minutes)
    if (
      formState.schedule_type === 'interval' &&
      (!Number.isInteger(intervalMinutes) || intervalMinutes < 15 || intervalMinutes > 1440)
    ) {
      setFormError(t('settings.rssFeeds.validation.intervalInvalid'))
      return
    }
    const maxItems = validateMaxItems()
    if (maxItems === null) {
      setFormError(t('settings.rssFeeds.validation.maxItemsInvalid'))
      return
    }
    const embedColor = formState.embed_color.trim().toUpperCase()
    if (!HEX_COLOR_RE.test(embedColor)) {
      setFormError(t('settings.rssFeeds.validation.colorInvalid'))
      return
    }
    const summaryLength = Number(formState.embed_summary_length)
    if (!Number.isInteger(summaryLength) || summaryLength < 0 || summaryLength > 500) {
      setFormError(t('settings.rssFeeds.validation.summaryLengthInvalid'))
      return
    }

    const payload: RssFeedRuleInput = {
      name,
      feed_url: formState.feed_url.trim(),
      channel_id: formState.channel_id.trim(),
      enabled: formState.enabled,
      schedule_type: formState.schedule_type,
      schedule_time: formState.schedule_time.trim(),
      interval_minutes: Number.isInteger(intervalMinutes) ? Math.min(1440, Math.max(15, intervalMinutes)) : 60,
      max_items: maxItems,
      embed_title: formState.embed_title.trim(),
      embed_color: embedColor,
      embed_layout: formState.embed_layout,
      embed_image_mode: formState.embed_image_mode,
      embed_summary_length: summaryLength,
      embed_show_footer: formState.embed_show_footer,
    }

    saveMutation.mutate({ ruleId: editingRuleId, payload })
  }

  const startEdit = (rule: RssFeedRule) => {
    setEditingRuleId(rule.id)
    setFormState(ruleToFormState(rule))
    setFormError(null)
    setPreviewItems(null)
    setPreviewError(null)
  }

  const cancelEdit = () => {
    setEditingRuleId(null)
    setFormState(emptyFormState(defaultChannelId))
    setFormError(null)
  }

  const channelMap = new Map(channels.map((ch) => [ch.id, ch]))
  const rules = rulesQuery.data ?? []
  const editingRule = editingRuleId !== null ? rules.find((r) => r.id === editingRuleId) : undefined
  const colorPickerValue = HEX_COLOR_RE.test(formState.embed_color.trim())
    ? formState.embed_color.trim()
    : DEFAULT_COLOR
  const parsedPreviewSummaryLen = Number(formState.embed_summary_length)
  const previewSummaryLen =
    Number.isInteger(parsedPreviewSummaryLen) && parsedPreviewSummaryLen >= 0 && parsedPreviewSummaryLen <= 500
      ? parsedPreviewSummaryLen
      : 150
  const previewHeader =
    formState.embed_title.trim() || formState.name.trim() || t('settings.rssFeeds.preview.defaultHeader')

  const layoutLabels: Record<EmbedLayout, string> = {
    cards: t('settings.rssFeeds.fields.layoutCards'),
    compact_list: t('settings.rssFeeds.fields.layoutCompactList'),
    headline: t('settings.rssFeeds.fields.layoutHeadline'),
  }

  return (
    <div className="rss-feeds-manager">
      <div className="rss-form-card">
        <div className="skill-create-header">
          <Rss aria-hidden="true" />
          <div style={{ flex: 1 }}>
            <h3>
              {editingRule
                ? t('settings.rssFeeds.editTitle', { name: editingRule.name })
                : t('settings.rssFeeds.createTitle')}
            </h3>
            <p>{t('settings.rssFeeds.createSubtitle')}</p>
          </div>
          {editingRuleId !== null && (
            <button type="button" className="button secondary" onClick={cancelEdit}>
              <X aria-hidden="true" />
              <span>{t('settings.rssFeeds.cancelEdit')}</span>
            </button>
          )}
        </div>

        <div className="form-grid">
          <label className="field">
            <span className="field-label">{t('settings.rssFeeds.fields.name')}</span>
            <input
              type="text"
              maxLength={80}
              placeholder={t('settings.rssFeeds.fields.namePlaceholder')}
              value={formState.name}
              onChange={(e) => setFormState((prev) => ({ ...prev, name: e.target.value }))}
            />
          </label>

          <label className="field">
            <span className="field-label">{t('settings.rssFeeds.fields.feedUrl')}</span>
            <input
              type="url"
              maxLength={500}
              placeholder={t('settings.rssFeeds.fields.feedUrlPlaceholder')}
              value={formState.feed_url}
              onChange={(e) => setFormState((prev) => ({ ...prev, feed_url: e.target.value }))}
            />
          </label>

          <label className="field">
            <span className="field-label">{t('settings.rssFeeds.fields.channel')}</span>
            <select
              value={formState.channel_id}
              disabled={channelsLoading}
              onChange={(e) => setFormState((prev) => ({ ...prev, channel_id: e.target.value }))}
            >
              {channelsLoading && (
                <option value={formState.channel_id}>{t('settings.rssFeeds.fields.channelLoading')}</option>
              )}
              {!channelsLoading && channels.length === 0 && (
                <option value="">{t('settings.rssFeeds.fields.channelEmpty')}</option>
              )}
              {!channelsLoading &&
                formState.channel_id &&
                !channelMap.has(formState.channel_id) && (
                  <option value={formState.channel_id}>#{formState.channel_id}</option>
                )}
              {channels.map((channel) => (
                <option key={channel.id} value={channel.id}>
                  {channel.category ? `${channel.category} ／ #${channel.name}` : `#${channel.name}`}
                </option>
              ))}
            </select>
          </label>

          <div className="field">
            <span className="field-label">{t('settings.rssFeeds.fields.scheduleType')}</span>
            <div className="rss-schedule-toggle" role="group">
              <button
                type="button"
                className={`rss-segment-btn ${formState.schedule_type === 'daily' ? 'is-active' : ''}`}
                onClick={() => setFormState((prev) => ({ ...prev, schedule_type: 'daily' }))}
              >
                {t('settings.rssFeeds.fields.dailyOption')}
              </button>
              <button
                type="button"
                className={`rss-segment-btn ${formState.schedule_type === 'interval' ? 'is-active' : ''}`}
                onClick={() => setFormState((prev) => ({ ...prev, schedule_type: 'interval' }))}
              >
                {t('settings.rssFeeds.fields.intervalOption')}
              </button>
            </div>
          </div>

          {formState.schedule_type === 'daily' ? (
            <label className="field">
              <span className="field-label">{t('settings.rssFeeds.fields.scheduleTime')}</span>
              <span className="field-hint">{t('settings.rssFeeds.fields.scheduleTimeHint')}</span>
              <input
                type="time"
                value={formState.schedule_time}
                onChange={(e) => setFormState((prev) => ({ ...prev, schedule_time: e.target.value }))}
              />
            </label>
          ) : (
            <label className="field">
              <span className="field-label">{t('settings.rssFeeds.fields.intervalMinutes')}</span>
              <span className="field-hint">{t('settings.rssFeeds.fields.intervalMinutesHint')}</span>
              <input
                type="number"
                min={15}
                max={1440}
                value={formState.interval_minutes}
                onChange={(e) =>
                  setFormState((prev) => ({ ...prev, interval_minutes: e.target.value }))
                }
              />
            </label>
          )}

          <label className="field">
            <span className="field-label">{t('settings.rssFeeds.fields.maxItems')}</span>
            <span className="field-hint">{t('settings.rssFeeds.fields.maxItemsHint')}</span>
            <input
              type="number"
              min={1}
              max={10}
              value={formState.max_items}
              onChange={(e) => setFormState((prev) => ({ ...prev, max_items: e.target.value }))}
            />
          </label>

          <label className="field">
            <span className="field-label">{t('settings.rssFeeds.fields.embedTitle')}</span>
            <input
              type="text"
              maxLength={256}
              placeholder={t('settings.rssFeeds.fields.embedTitlePlaceholder')}
              value={formState.embed_title}
              onChange={(e) => setFormState((prev) => ({ ...prev, embed_title: e.target.value }))}
            />
          </label>

          <label className="field">
            <span className="field-label">{t('settings.rssFeeds.fields.embedColor')}</span>
            <span className="field-hint">{t('settings.rssFeeds.fields.embedColorHint')}</span>
            <div className="rss-color-input">
              <input
                type="color"
                aria-label={t('settings.rssFeeds.fields.embedColor')}
                value={colorPickerValue}
                onChange={(e) =>
                  setFormState((prev) => ({ ...prev, embed_color: e.target.value.toUpperCase() }))
                }
              />
              <input
                type="text"
                maxLength={7}
                value={formState.embed_color}
                onChange={(e) => setFormState((prev) => ({ ...prev, embed_color: e.target.value }))}
              />
            </div>
          </label>

          <div className="field">
            <span className="field-label">{t('settings.rssFeeds.fields.embedLayout')}</span>
            <div className="rss-option-toggle" role="group">
              {(['cards', 'compact_list', 'headline'] as const).map((layout) => (
                <button
                  key={layout}
                  type="button"
                  className={`rss-segment-btn ${formState.embed_layout === layout ? 'is-active' : ''}`}
                  onClick={() => setFormState((prev) => ({ ...prev, embed_layout: layout }))}
                >
                  {layoutLabels[layout]}
                </button>
              ))}
            </div>
          </div>

          <div className="field">
            <span className="field-label">{t('settings.rssFeeds.fields.embedImageMode')}</span>
            <div className="rss-option-toggle" role="group">
              {([
                ['thumbnail', t('settings.rssFeeds.fields.imageThumbnail')],
                ['banner', t('settings.rssFeeds.fields.imageBanner')],
                ['none', t('settings.rssFeeds.fields.imageNone')],
              ] as const).map(([mode, label]) => (
                <button
                  key={mode}
                  type="button"
                  className={`rss-segment-btn ${formState.embed_image_mode === mode ? 'is-active' : ''}`}
                  onClick={() => setFormState((prev) => ({ ...prev, embed_image_mode: mode }))}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="field">
            <span className="field-label">{t('settings.rssFeeds.fields.embedSummaryLength')}</span>
            <span className="field-hint">{t('settings.rssFeeds.fields.embedSummaryLengthHint')}</span>
            <div className="rss-summary-control">
              <div className="rss-preset-group" role="group">
                {SUMMARY_PRESETS.map((preset) => (
                  <button
                    key={preset}
                    type="button"
                    className={`rss-segment-btn ${Number(formState.embed_summary_length) === preset ? 'is-active' : ''}`}
                    onClick={() =>
                      setFormState((prev) => ({ ...prev, embed_summary_length: String(preset) }))
                    }
                  >
                    {preset === 0 ? t('settings.rssFeeds.fields.embedSummaryHide') : preset}
                  </button>
                ))}
              </div>
              <input
                type="number"
                min={0}
                max={500}
                aria-label={t('settings.rssFeeds.fields.embedSummaryLength')}
                value={formState.embed_summary_length}
                onChange={(e) =>
                  setFormState((prev) => ({ ...prev, embed_summary_length: e.target.value }))
                }
              />
            </div>
          </div>
        </div>

        <div className="rss-form-footer">
          <div className="rss-checkbox-group">
            <label className="skill-checkbox">
              <input
                type="checkbox"
                checked={formState.enabled}
                onChange={(e) => setFormState((prev) => ({ ...prev, enabled: e.target.checked }))}
              />
              <span>{t('settings.rssFeeds.fields.enabledLabel')}</span>
            </label>
            <label className="skill-checkbox">
              <input
                type="checkbox"
                checked={formState.embed_show_footer}
                onChange={(e) =>
                  setFormState((prev) => ({ ...prev, embed_show_footer: e.target.checked }))
                }
              />
              <span>{t('settings.rssFeeds.fields.embedShowFooterLabel')}</span>
            </label>
          </div>

          <div className="rss-form-actions">
            <button
              type="button"
              className="button secondary"
              disabled={previewMutation.isPending || !formState.feed_url.trim()}
              onClick={handlePreview}
            >
              {previewMutation.isPending ? (
                <Loader2 className="spin" aria-hidden="true" />
              ) : (
                <Eye aria-hidden="true" />
              )}
              <span>
                {previewMutation.isPending
                  ? t('settings.rssFeeds.actions.previewing')
                  : t('settings.rssFeeds.actions.preview')}
              </span>
            </button>

            <button
              type="button"
              className="button primary"
              disabled={saveMutation.isPending}
              onClick={handleSubmit}
            >
              {saveMutation.isPending ? (
                <Loader2 className="spin" aria-hidden="true" />
              ) : editingRuleId !== null ? (
                <Check aria-hidden="true" />
              ) : (
                <Plus aria-hidden="true" />
              )}
              <span>
                {saveMutation.isPending
                  ? editingRuleId !== null
                    ? t('settings.rssFeeds.actions.saving')
                    : t('settings.rssFeeds.actions.creating')
                  : editingRuleId !== null
                    ? t('settings.rssFeeds.actions.save')
                    : t('settings.rssFeeds.actions.create')}
              </span>
            </button>
          </div>
        </div>

        {formError && (
          <p className="field-error" role="alert">
            {formError}
          </p>
        )}

        {previewError && (
          <p className="field-error" role="alert">
            {previewError}
          </p>
        )}

        {previewItems !== null && (
          <div className="rss-preview-panel">
            <div className="rss-preview-header">
              <div>
                <strong>{t('settings.rssFeeds.preview.title', { count: previewItems.length })}</strong>
                <p className="rss-preview-subtitle">{t('settings.rssFeeds.preview.subtitle')}</p>
              </div>
              <button
                type="button"
                className="skill-icon-action"
                aria-label={t('settings.rssFeeds.preview.close')}
                onClick={() => setPreviewItems(null)}
              >
                <X aria-hidden="true" />
              </button>
            </div>
            {previewItems.length === 0 ? (
              <p className="rss-preview-empty">{t('settings.rssFeeds.preview.empty')}</p>
            ) : (
              <DiscordEmbedPreview
                items={previewItems}
                header={previewHeader}
                accentColor={colorPickerValue}
                layout={formState.embed_layout}
                imageMode={formState.embed_image_mode}
                summaryLength={previewSummaryLen}
                showFooter={formState.embed_show_footer}
                moreTitle={t('settings.rssFeeds.preview.moreTitle', { header: previewHeader })}
              />
            )}
          </div>
        )}
      </div>

      <div className="skills-list-wrapper">
        <div className="skills-list-toolbar">
          <div className="skills-list-title">
            <h3>{t('settings.rssFeeds.list.title', { count: rules.length })}</h3>
            <span>{t('settings.rssFeeds.list.subtitle')}</span>
          </div>
          <button
            type="button"
            className="button secondary skills-refresh-btn"
            disabled={rulesQuery.isFetching}
            onClick={() => void rulesQuery.refetch()}
          >
            <RefreshCw className={rulesQuery.isFetching ? 'spin' : ''} aria-hidden="true" />
            <span>{t('settings.rssFeeds.actions.refresh')}</span>
          </button>
        </div>

        {rulesQuery.isLoading ? (
          <div className="skills-empty-state">
            <Loader2 className="spin" aria-hidden="true" />
            <span>{t('settings.rssFeeds.list.loading')}</span>
          </div>
        ) : rulesQuery.isError ? (
          <div className="skills-empty-state error">
            <span>{rulesQuery.error.message}</span>
          </div>
        ) : rules.length === 0 ? (
          <div className="skills-empty-state">
            <span>{t('settings.rssFeeds.list.empty')}</span>
          </div>
        ) : (
          <div className="rss-rules-list">
            {rules.map((rule) => {
              const targetChannel = channelMap.get(rule.channel_id)
              const channelLabel = targetChannel
                ? `#${targetChannel.name}`
                : t('settings.rssFeeds.list.unknownChannel', { id: rule.channel_id })
              const scheduleSummary =
                rule.schedule_type === 'daily'
                  ? t('settings.rssFeeds.list.scheduleDaily', { time: rule.schedule_time })
                  : t('settings.rssFeeds.list.scheduleInterval', { minutes: rule.interval_minutes })
              const isForce = Boolean(forceByRule[rule.id])
              const isTriggering = triggeringId === rule.id
              const isToggling = togglingId === rule.id
              const isConfirmingDelete = confirmDeleteId === rule.id
              const feedback =
                triggerFeedback?.ruleId === rule.id ? triggerFeedback : null

              return (
                <article
                  key={rule.id}
                  className={`rss-rule-card ${rule.enabled ? '' : 'is-paused'} ${
                    !moduleEnabled ? 'is-dimmed' : ''
                  }`}
                >
                  <div className="rss-rule-main">
                    <div className="rss-rule-header">
                      <span
                        className="rss-color-swatch"
                        style={{ backgroundColor: rule.embed_color }}
                        title={rule.embed_color}
                      />
                      <div className="rss-rule-title-group">
                        <div className="rss-rule-title-row">
                          <h4>{rule.name}</h4>
                          {rule.embed_title && (
                            <span className="module-pill">{rule.embed_title}</span>
                          )}
                        </div>
                        <a
                          href={rule.feed_url}
                          target="_blank"
                          rel="noreferrer"
                          className="rss-rule-url"
                        >
                          {rule.feed_url}
                        </a>
                      </div>
                      <label
                        className={`toggle-switch-control ${
                          rule.enabled ? 'is-enabled' : 'is-disabled'
                        }`}
                      >
                        <span className="toggle-switch-track">
                          <input
                            type="checkbox"
                            checked={rule.enabled}
                            disabled={isToggling}
                            onChange={(e) =>
                              toggleMutation.mutate({ ruleId: rule.id, enabled: e.target.checked })
                            }
                          />
                          <span className="toggle-switch-thumb" />
                        </span>
                        <span className="toggle-switch-text">
                          {rule.enabled ? t('common.enabled') : t('common.disabled')}
                        </span>
                      </label>
                    </div>

                    <div className="rss-rule-meta">
                      <span className="module-pill">{channelLabel}</span>
                      <span className="module-pill">
                        <Clock aria-hidden="true" style={{ width: 13, height: 13 }} />
                        {scheduleSummary}
                      </span>
                      <span className="module-pill">
                        {t('settings.rssFeeds.list.maxItemsBadge', { count: rule.max_items })}
                      </span>
                      <span className="module-pill">
                        {layoutLabels[rule.embed_layout ?? 'cards']}
                      </span>
                    </div>

                    <div className="rss-rule-timestamps">
                      <span>
                        {t('settings.rssFeeds.list.lastPosted')}:{' '}
                        {formatTimestamp(rule.last_posted_at, t('settings.rssFeeds.list.neverRun'))}
                      </span>
                      <span>
                        {t('settings.rssFeeds.list.lastChecked')}:{' '}
                        {formatTimestamp(rule.last_checked_at, t('settings.rssFeeds.list.neverRun'))}
                      </span>
                    </div>
                  </div>

                  <div className="rss-rule-actions">
                    <label className="skill-checkbox">
                      <input
                        type="checkbox"
                        checked={isForce}
                        onChange={(e) =>
                          setForceByRule((prev) => ({ ...prev, [rule.id]: e.target.checked }))
                        }
                      />
                      <span>{t('settings.rssFeeds.actions.forceBypass')}</span>
                    </label>

                    <div className="rss-rule-buttons">
                      <button
                        type="button"
                        className="button secondary"
                        disabled={isTriggering}
                        onClick={() => triggerMutation.mutate({ ruleId: rule.id, force: isForce })}
                      >
                        {isTriggering ? (
                          <Loader2 className="spin" aria-hidden="true" />
                        ) : (
                          <Play aria-hidden="true" />
                        )}
                        <span>
                          {isTriggering
                            ? t('settings.rssFeeds.actions.triggering')
                            : t('settings.rssFeeds.actions.triggerNow')}
                        </span>
                      </button>

                      <button
                        type="button"
                        className="skill-icon-action"
                        title={t('settings.rssFeeds.actions.edit')}
                        aria-label={`${t('settings.rssFeeds.actions.edit')} ${rule.name}`}
                        onClick={() => startEdit(rule)}
                      >
                        <Pencil aria-hidden="true" />
                      </button>

                      {isConfirmingDelete ? (
                        <div className="skill-delete-confirm">
                          <button
                            type="button"
                            className="skill-confirm-danger"
                            disabled={deleteMutation.isPending}
                            onClick={() => deleteMutation.mutate(rule.id)}
                          >
                            {t('settings.rssFeeds.actions.confirmDelete')}
                          </button>
                          <button
                            type="button"
                            className="skill-confirm-cancel"
                            onClick={() => setConfirmDeleteId(null)}
                          >
                            {t('settings.rssFeeds.actions.cancel')}
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          className="skill-icon-action danger"
                          title={t('settings.rssFeeds.actions.delete')}
                          aria-label={`${t('settings.rssFeeds.actions.delete')} ${rule.name}`}
                          onClick={() => setConfirmDeleteId(rule.id)}
                        >
                          <Trash2 aria-hidden="true" />
                        </button>
                      )}
                    </div>
                  </div>

                  {feedback && (
                    <p
                      className={feedback.isError ? 'field-error' : 'rss-trigger-success'}
                      role={feedback.isError ? 'alert' : 'status'}
                    >
                      {feedback.message}
                    </p>
                  )}
                </article>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
