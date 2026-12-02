const params = new URLSearchParams(location.search);
export const locale = (params.get('lang') ?? params.get('from')) === 'en' ? 'en' : 'zh-CN';

export function t(chinese, english) {
  return locale === 'en' ? english : chinese;
}
