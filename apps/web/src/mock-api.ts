// Mock backend for `pnpm run web:mock`. Active only in Vite `mock` mode; no login or API server needed.
import {
  ApiError,
  type GuildSettings,
  type GuildSkill,
  type RssFeedItem,
  type RssFeedRule,
  type RssFeedRuleInput,
} from './api'
import { MOCK_GUILD_ID } from './mock-constants'

const user = {
  id: '200000000000000001',
  username: 'mock-admin',
  global_name: 'Mock 管理員',
  avatar_url: null,
}

const guilds = [
  { id: MOCK_GUILD_ID, name: '喵湯測試伺服器 (Mock)', icon: null, icon_url: null },
  { id: '100000000000000002', name: '第二個 Mock 伺服器', icon: null, icon_url: null },
]

const categories = [
  { id: '300000000000000001', name: '🎮｜遊戲揪團' },
  { id: '300000000000000002', name: '🎲｜桌遊' },
  { id: '300000000000000003', name: '💬｜閒聊' },
]

const channels = [
  { id: '400000000000000001', name: '📣｜揪團通知', category: '一般' },
  { id: '400000000000000002', name: '🎯｜社群入口', category: '一般' },
  { id: '400000000000000003', name: '🎮｜遊戲大廳', category: '🎮｜遊戲揪團' },
  { id: '400000000000000004', name: '🎲｜桌遊討論', category: '🎲｜桌遊' },
  { id: '400000000000000005', name: '💬｜綜合閒聊', category: '💬｜閒聊' },
]

function defaultSettings(): GuildSettings {
  return {
    auto_voice_enabled: true,
    auto_voice_trigger: '➕ 建立語音頻道',
    auto_voice_suffix: '語音房',
    auto_voice_limit: 6,
    private_rooms_enabled: true,
    private_category: '🔒 私人湯',
    private_trigger: '➕ 開設私人包廂',
    private_suffix: '的包廂',
    private_limit: 4,
    password_channel: '🔑｜輸入密碼',
    skills_enabled: true,
    skill_prefix: '湯技：',
    skill_panel_channel: '🎯｜社群入口',
    skill_panel_direct_join_skills: ['鍛造術', '遊戲術', '墨繪術'],
    party_enabled: true,
    party_panel_channel: '',
    party_notification_channel: '400000000000000001',
    party_panel_title: '🎯 社群入口',
    party_panel_description: '選擇興趣湯技，或直接開房找夥伴。',
    party_panel_create_heading: '建立房間',
    party_panel_create_description: '按下按鈕填寫表單，Bot 會建立語音房並通知同好。',
    party_panel_list_heading: '查看房間',
    party_panel_list_description: '挑選進行中的揪團，加入語音後按「進入揪團」。',
    party_panel_create_label: '建立房間',
    party_panel_list_label: '查看房間',
    skill_panel_title: '🏷️ 湯技面板',
    skill_panel_description: '加入湯技即可取得身分組與專屬頻道，可同時加入多個。',
    skill_panel_footer: '邀請碼請向管理員索取',
    leveling_enabled: true,
    xp_per_message_min: 15,
    xp_per_message_max: 25,
    xp_message_cooldown: 60,
    xp_per_voice_tick: 10,
    xp_voice_interval: 300,
    xp_daily_base: 50,
    levelup_channel: '等級公告',
    level_roles: [
      [1, '🌱 湯友 LV1 新手湯友', 0x95a5a6],
      [5, '🍵 湯友 LV5 泡湯常客', 0x3498db],
      [10, '♨️ 湯友 LV10 溫泉達人', 0x2ecc71],
      [20, '💎 湯友 LV20 湯中豪傑', 0x9b59b6],
      [50, '🏆 湯友 LV50 湯神', 0xffd700],
    ],
    rss_feeds_enabled: true,
  }
}

const store = new Map<string, GuildSettings>()
const skillsStore = new Map<string, GuildSkill[]>()
const rssFeedsStore = new Map<string, RssFeedRule[]>()
let nextRssRuleId = 1

function randomInviteCode(): string {
  const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
  return Array.from({ length: 8 }, () => alphabet[Math.floor(Math.random() * alphabet.length)]).join('')
}

function defaultSkills(): GuildSkill[] {
  return [
    {
      name: '遊戲術',
      emoji: '🎮',
      category_name: '湯技：遊戲術 🎮',
      role_name: '湯技：遊戲術',
      member_count: 28,
      invite_code: 'GAME7X9K',
      direct_join: true,
    },
    {
      name: '鍛造術',
      emoji: '⚒️',
      category_name: '湯技：鍛造術 ⚒️',
      role_name: '湯技：鍛造術',
      member_count: 14,
      invite_code: 'FORG3M2P',
      direct_join: true,
    },
    {
      name: '墨繪術',
      emoji: '🎨',
      category_name: '湯技：墨繪術 🎨',
      role_name: '湯技：墨繪術',
      member_count: 9,
      invite_code: 'ARTS8Q4W',
      direct_join: true,
    },
    {
      name: '秘傳煉金',
      emoji: '🧪',
      category_name: '湯技：秘傳煉金 🧪',
      role_name: '湯技：秘傳煉金',
      member_count: 5,
      invite_code: 'ALCH5V9Z',
      direct_join: false,
    },
  ]
}

function getMockSettings(guildId: string): GuildSettings {
  if (!store.has(guildId)) store.set(guildId, defaultSettings())
  return store.get(guildId)!
}

function getMockSkills(guildId: string): GuildSkill[] {
  if (!skillsStore.has(guildId)) skillsStore.set(guildId, defaultSkills())
  const currentSettings = getMockSettings(guildId)
  const directSet = new Set(currentSettings.skill_panel_direct_join_skills)
  return skillsStore.get(guildId)!.map((skill) => ({
    ...skill,
    direct_join: directSet.has(skill.name),
  }))
}

function getMockRssFeeds(guildId: string): RssFeedRule[] {
  if (!rssFeedsStore.has(guildId)) rssFeedsStore.set(guildId, [])
  return rssFeedsStore.get(guildId)!
}

function validateMockFeedUrl(rawUrl: unknown): string {
  if (typeof rawUrl !== 'string' || !rawUrl.trim()) {
    throw new ApiError('feed_url is required', 422)
  }
  const normalized = rawUrl.trim()
  try {
    const parsed = new URL(normalized)
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      throw new Error('invalid protocol')
    }
    return normalized
  } catch {
    throw new ApiError('feed_url must be a valid http:// or https:// URL', 422)
  }
}

function buildMockFeedItems(feedUrl: string, maxItems: number): RssFeedItem[] {
  const host = new URL(feedUrl).hostname
  const now = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  const taipeiNow = new Date(now.getTime() + 8 * 60 * 60 * 1000)
  const formatted = `${taipeiNow.getUTCFullYear()}/${pad(taipeiNow.getUTCMonth() + 1)}/${pad(taipeiNow.getUTCDate())} ${pad(taipeiNow.getUTCHours())}:${pad(taipeiNow.getUTCMinutes())}`
  const svgThumb =
    'data:image/svg+xml;utf8,' +
    encodeURIComponent(
      '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180" viewBox="0 0 320 180"><rect width="320" height="180" rx="12" fill="#5865F2"/><text x="50%" y="52%" dominant-baseline="middle" text-anchor="middle" fill="#ffffff" font-family="sans-serif" font-size="22" font-weight="700">RSS PREVIEW</text></svg>',
    )

  return Array.from({ length: Math.min(3, maxItems) }, (_, index) => ({
    title: `[Mock] ${host} 最新文章 #${index + 1}`,
    link: `${feedUrl.replace(/\/$/, '')}/article-${index + 1}`,
    summary: `這是來自 ${host} 的第 ${index + 1} 則模擬 RSS/Atom 文章摘要（已清理 HTML 標籤並正規化空白），支援動態調整摘要截斷長度與圖片顯示模式，協助您在儲存規則前即時確認 Discord Embed 排版效果。`,
    published: formatted,
    image_url: index < 2 ? svgThumb : null,
  }))
}

function delay<T>(value: T): Promise<T> {
  return new Promise((resolve) => setTimeout(() => resolve(value), 150))
}

export async function mockRequest(path: string, init?: RequestInit): Promise<unknown> {
  const method = (init?.method ?? 'GET').toUpperCase()
  if (path === '/api/me') return delay({ user })
  if (path === '/api/guilds') return delay({ guilds })

  const match = /^\/api\/guilds\/([^/]+)\/(settings|categories|channels|skills)$/.exec(path)
  if (match) {
    const guildId = decodeURIComponent(match[1]!)
    if (match[2] === 'categories') return delay({ categories })
    if (match[2] === 'channels') return delay({ channels })
    if (match[2] === 'skills') {
      const currentSkills = getMockSkills(guildId)
      if (method === 'GET') {
        return delay({ skills: currentSkills })
      }
      if (method === 'POST') {
        const body = JSON.parse(String(init?.body ?? '{}')) as { name?: string; emoji?: string }
        const name = (body.name ?? '').trim()
        const emoji = body.emoji?.trim() || null
        if (!name) throw new ApiError('請輸入湯技名稱', 422)
        if (name.includes(' ')) throw new ApiError('湯技名稱不可包含空白字元', 422)
        if (currentSkills.some((s) => s.name === name)) {
          throw new ApiError(`湯技「${name}」已經存在`, 409)
        }
        const settings = getMockSettings(guildId)
        const created: GuildSkill = {
          name,
          emoji,
          category_name: emoji ? `${settings.skill_prefix}${name} ${emoji}` : `${settings.skill_prefix}${name}`,
          role_name: `${settings.skill_prefix}${name}`,
          member_count: 1,
          invite_code: randomInviteCode(),
          direct_join: settings.skill_panel_direct_join_skills.includes(name),
        }
        skillsStore.set(guildId, [...currentSkills, created])
        return delay({ skill: created })
      }
    }
    if (method === 'PUT') {
      const body = JSON.parse(String(init?.body ?? '{}')) as GuildSettings
      store.set(guildId, body)
      return delay({ settings: body })
    }
    return delay({ settings: getMockSettings(guildId) })
  }

  const skillActionMatch = /^\/api\/guilds\/([^/]+)\/skills\/([^/]+)(?:\/(regenerate-code))?$/.exec(path)
  if (skillActionMatch) {
    const guildId = decodeURIComponent(skillActionMatch[1]!)
    const skillName = decodeURIComponent(skillActionMatch[2]!)
    const action = skillActionMatch[3]
    const currentSkills = getMockSkills(guildId)

    if (action === 'regenerate-code' && method === 'POST') {
      const target = currentSkills.find((s) => s.name === skillName)
      if (!target) throw new ApiError(`找不到湯技「${skillName}」`, 404)
      const invite_code = randomInviteCode()
      skillsStore.set(
        guildId,
        currentSkills.map((s) => (s.name === skillName ? { ...s, invite_code } : s)),
      )
      return delay({ invite_code })
    }

    if (!action && method === 'DELETE') {
      skillsStore.set(
        guildId,
        currentSkills.filter((s) => s.name !== skillName),
      )
      return delay(null)
    }
  }

  const rssCollectionMatch = /^\/api\/guilds\/([^/]+)\/rss-feeds$/.exec(path)
  if (rssCollectionMatch) {
    const guildId = decodeURIComponent(rssCollectionMatch[1]!)
    const rules = getMockRssFeeds(guildId)
    if (method === 'GET') {
      return delay({ rules })
    }
    if (method === 'POST') {
      const body = JSON.parse(String(init?.body ?? '{}')) as Partial<RssFeedRuleInput>
      const name = (body.name ?? '').trim()
      if (!name) throw new ApiError('name is required', 422)
      const feedUrl = validateMockFeedUrl(body.feed_url)
      if (!body.channel_id) throw new ApiError('channel_id is required', 422)
      const now = new Date().toISOString()
      const created: RssFeedRule = {
        id: nextRssRuleId++,
        guild_id: guildId,
        name,
        feed_url: feedUrl,
        channel_id: String(body.channel_id),
        enabled: body.enabled ?? true,
        schedule_type: body.schedule_type ?? 'daily',
        schedule_time: body.schedule_time ?? '08:00',
        interval_minutes: body.interval_minutes ?? 60,
        max_items: body.max_items ?? 5,
        embed_title: (body.embed_title ?? '').trim(),
        embed_color: (body.embed_color ?? '#5865F2').toUpperCase(),
        embed_layout: body.embed_layout ?? 'cards',
        embed_image_mode: body.embed_image_mode ?? 'thumbnail',
        embed_summary_length: body.embed_summary_length ?? 150,
        embed_show_footer: body.embed_show_footer ?? true,
        last_checked_at: null,
        last_posted_at: null,
        created_at: now,
        updated_at: now,
      }
      rssFeedsStore.set(guildId, [...rules, created])
      return delay({ rule: created })
    }
  }

  const rssPreviewMatch = /^\/api\/guilds\/([^/]+)\/rss-feeds\/preview$/.exec(path)
  if (rssPreviewMatch && method === 'POST') {
    const body = JSON.parse(String(init?.body ?? '{}')) as { feed_url?: string; max_items?: number }
    const feedUrl = validateMockFeedUrl(body.feed_url)
    const maxItems = Math.max(1, Math.min(10, Number(body.max_items ?? 5)))
    return delay({ items: buildMockFeedItems(feedUrl, maxItems) })
  }

  const rssItemMatch = /^\/api\/guilds\/([^/]+)\/rss-feeds\/(\d+)(?:\/(trigger))?$/.exec(path)
  if (rssItemMatch) {
    const guildId = decodeURIComponent(rssItemMatch[1]!)
    const ruleId = Number(rssItemMatch[2]!)
    const action = rssItemMatch[3]
    const rules = getMockRssFeeds(guildId)
    const existing = rules.find((rule) => rule.id === ruleId)
    if (!existing) throw new ApiError('RSS feed rule not found', 404)

    if (action === 'trigger' && method === 'POST') {
      const now = new Date().toISOString()
      const items = buildMockFeedItems(existing.feed_url, existing.max_items)
      const updatedRule: RssFeedRule = {
        ...existing,
        last_checked_at: now,
        last_posted_at: now,
      }
      rssFeedsStore.set(
        guildId,
        rules.map((rule) => (rule.id === ruleId ? updatedRule : rule)),
      )
      return delay({ posted_count: items.length, items, rule: updatedRule })
    }

    if (!action && method === 'PUT') {
      const body = JSON.parse(String(init?.body ?? '{}')) as Partial<RssFeedRuleInput>
      const feedUrl = body.feed_url !== undefined ? validateMockFeedUrl(body.feed_url) : existing.feed_url
      const updatedRule: RssFeedRule = {
        ...existing,
        ...body,
        feed_url: feedUrl,
        embed_title: body.embed_title !== undefined ? body.embed_title.trim() : existing.embed_title,
        embed_color: body.embed_color !== undefined ? body.embed_color.toUpperCase() : existing.embed_color,
        embed_layout: body.embed_layout ?? existing.embed_layout,
        embed_image_mode: body.embed_image_mode ?? existing.embed_image_mode,
        embed_summary_length: body.embed_summary_length ?? existing.embed_summary_length,
        embed_show_footer: body.embed_show_footer ?? existing.embed_show_footer,
        updated_at: new Date().toISOString(),
      }
      rssFeedsStore.set(
        guildId,
        rules.map((rule) => (rule.id === ruleId ? updatedRule : rule)),
      )
      return delay({ rule: updatedRule })
    }

    if (!action && method === 'DELETE') {
      rssFeedsStore.set(
        guildId,
        rules.filter((rule) => rule.id !== ruleId),
      )
      return delay(null)
    }
  }

  throw new Error(`[mock] Unhandled request: ${method} ${path}`)
}
