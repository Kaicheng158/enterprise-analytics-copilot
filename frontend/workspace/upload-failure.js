// Both clients use bounded categories. Never show arbitrary exception or server text.
export function uploadFailure(error,sent,translate){
  if(error.code==="product_validation_unavailable")
    return translate("File validation could not finish. Try again later.","文件校验未完成，请稍后重试。");
  if(error.code==="product_persistence_parse_unavailable")
    return translate("The storage check failed. Review saved versions before trying again.",
      "入库复核未完成，请先查看已保存的版本再重试。");
  if(error.status===413)return translate("The file exceeds the upload limit.","文件超过上传限制。");
  if(error.status===429)return translate("Check your storage quota before retrying.","请先核对存储配额再重试。");
  if(!sent || [400,422].includes(error.status))
    return translate("Upload failed. Check the file, name and column definitions before choosing it again.",
      "上传未完成，请核对文件、名称与列定义后重新选择。");
  return translate("Upload status unknown. Check saved versions before retrying.",
    "上传状态未确认，请先检查已保存的版本，避免重复提交。");
}
