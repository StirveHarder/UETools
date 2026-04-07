# -*- coding: utf-8 -*-
import unreal
from Utilities.Utils import Singleton


class StaticMeshBatchController(metaclass=Singleton):
    """UE5.1-5.5 静态网格批量设置工具（多版本兼容）"""

    def __init__(self, json_path: str):
        self.json_path = json_path
        self.data: unreal.ChameleonData = unreal.PythonBPLib.get_chameleon_data(self.json_path)
        
        # UI 元素映射
        self.ui_output = "OutputLog"
        self.ui_status = "StatusText"
        self.ui_progress = "ProgressBar"
        self.ui_chk_full_precision_uv = "CheckFullPrecisionUV"
        self.ui_chk_sync_build_flags = "CheckSyncBuildFlags"
        
        # 获取引擎子系统
        self.mesh_subsystem = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
        self.asset_lib = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
        
        # 检测引擎版本
        self.engine_version = self._get_engine_version()

    def append_log(self, msg: str):
        """追加日志到输出面板"""
        current = self.data.get_text(self.ui_output)
        self.data.set_text(self.ui_output, current + msg + "\n")

    def clear_log(self):
        """清除日志"""
        self.data.set_text(self.ui_output, "")

    def set_status(self, msg: str):
        """设置状态信息"""
        self.data.set_text(self.ui_status, msg)

    def _get_enabled_options(self):
        """读取 UI 上当前启用的批处理选项。"""
        return {
            "full_precision_uv": self.data.get_is_checked(self.ui_chk_full_precision_uv),
            "sync_build_flags": self.data.get_is_checked(self.ui_chk_sync_build_flags),
        }

    def _get_lod_count(self, mesh):
        """兼容不同 UE 版本获取 LOD 数量。"""
        try:
            return mesh.get_num_lods()
        except Exception:
            return unreal.EditorStaticMeshLibrary.get_lod_count(mesh)

    def _get_lod_build_settings(self, mesh, lod_index):
        """兼容不同 UE 版本获取 LOD BuildSettings。"""
        if self.mesh_subsystem and hasattr(self.mesh_subsystem, 'get_lod_build_settings'):
            return self.mesh_subsystem.get_lod_build_settings(mesh, lod_index)
        return unreal.EditorStaticMeshLibrary.get_lod_build_settings(mesh, lod_index)

    def _set_lod_build_settings(self, mesh, lod_index, build_settings):
        """兼容不同 UE 版本设置 LOD BuildSettings。"""
        if self.mesh_subsystem and hasattr(self.mesh_subsystem, 'set_lod_build_settings'):
            self.mesh_subsystem.set_lod_build_settings(mesh, lod_index, build_settings)
            return
        unreal.EditorStaticMeshLibrary.set_lod_build_settings(mesh, lod_index, build_settings)

    def _get_property_value(self, obj, prop_name, default=False):
        """优先使用 editor property 读取 UE struct 字段。"""
        try:
            return obj.get_editor_property(prop_name)
        except Exception:
            return getattr(obj, prop_name, default)

    def _set_property_value(self, obj, prop_name, value):
        """优先使用 editor property 写入 UE struct 字段。"""
        try:
            obj.set_editor_property(prop_name, value)
            return True
        except Exception:
            try:
                setattr(obj, prop_name, value)
                return True
            except Exception:
                return False

    def _apply_mesh_changes(self, mesh, mesh_path):
        """应用并保存静态网格修改，避免 reimport 覆盖构建设置。"""
        try:
            mesh.modify()
        except Exception:
            pass

        try:
            mesh.post_edit_change()
        except Exception:
            pass

        try:
            mesh.mark_package_dirty()
        except Exception:
            pass

        try:
            if self.mesh_subsystem and hasattr(self.mesh_subsystem, 'build_static_mesh'):
                self.mesh_subsystem.build_static_mesh(mesh)
                self.append_log("  已重建网格")
        except Exception as exc:
            self.append_log(f"  网格重建不可用: {str(exc)}")

        try:
            self.asset_lib.save_asset(mesh_path)
            self.append_log("  已保存资产")
        except Exception as exc:
            self.append_log(f"  保存失败: {str(exc)}")

    def _verify_settings(self, mesh, lod_index, expected_pairs):
        """读回校验关键设置是否真正写入。"""
        current_settings = self._get_lod_build_settings(mesh, lod_index)
        for prop_name, expected_value in expected_pairs:
            if not prop_name:
                continue
            current_value = self._get_property_value(current_settings, prop_name, None)
            if current_value != expected_value:
                return False, f"{prop_name}={current_value}"
        return True, "ok"

    def _get_engine_version(self):
        """获取UE引擎版本号"""
        try:
            # 尝试从系统库获取版本
            if hasattr(unreal, 'SystemLibrary'):
                engine_version_str = unreal.SystemLibrary.get_engine_version()
                if engine_version_str:
                    parts = engine_version_str.split('.')
                    if len(parts) >= 2:
                        return f"{parts[0]}.{parts[1]}"
        except Exception as e:
            pass
        
        return "Unknown"

    def execute_batch_update(self):
        """执行批量更新网格设置（支持UE5.1-5.5）"""
        try:
            self.clear_log()
            self.append_log("=" * 60)
            self.append_log(f"🚀 开始执行批量更新... (UE {self.engine_version})")
            self.append_log("=" * 60)

            enabled_options = self._get_enabled_options()
            if not enabled_options["full_precision_uv"] and not enabled_options["sync_build_flags"]:
                msg = "❌ 请至少勾选一个处理选项后再执行。"
                self.append_log(msg)
                self.set_status(msg)
                unreal.log_warning(msg)
                return

            self.append_log(
                "📋 当前选项: 全UV精度={}, 同步高精度切线基与重算法线/切线={}".format(
                    "开" if enabled_options["full_precision_uv"] else "关",
                    "开" if enabled_options["sync_build_flags"] else "关",
                )
            )
            
            # 获取选中的资产
            selected_assets = unreal.EditorUtilityLibrary.get_selected_assets()
            static_meshes = [a for a in selected_assets if isinstance(a, unreal.StaticMesh)]

            if not static_meshes:
                msg = "❌ 未选中任何静态网格。请在内容浏览器中先选择网格资产。"
                self.append_log(msg)
                self.set_status(msg)
                unreal.log_warning(msg)
                return

            self.append_log(f"📦 检测到 {len(static_meshes)} 个静态网格")
            
            with unreal.ScopedEditorTransaction("静态网格批量设置更新") as trans:
                success_count = 0
                failed_count = 0
                skip_count = 0
                
                for idx, mesh in enumerate(static_meshes):
                    mesh_name = mesh.get_name()
                    mesh_path = self.asset_lib.get_path_name_for_loaded_asset(mesh)
                    
                    try:
                        # 更新状态
                        self.set_status(f"处理中: {mesh_name} ({idx + 1}/{len(static_meshes)})")
                        
                        # 检查 LOD 数据
                        lod_count = self._get_lod_count(mesh)
                        if lod_count == 0:
                            msg = f"⚠️ {mesh_name} 没有LOD数据，跳过"
                            self.append_log(msg)
                            unreal.log_warning(msg)
                            failed_count += 1
                            continue

                        # 检测LOD0的构建设置
                        try:
                            build_settings = self._get_lod_build_settings(mesh, 0)
                        except Exception as e:
                            msg = f"❌ {mesh_name} 无法获取LOD构建设置: {str(e)}"
                            self.append_log(msg)
                            failed_count += 1
                            continue

                        # “全UV精度” 对应 use_full_precision_u_vs，和高精度切线基不是同一个开关。
                        full_precision_uv_prop = self._find_property_smart(build_settings, [
                            'use_full_precision_u_vs',
                            'use_full_precision_uvs',
                            'bUseFullPrecisionUVs'
                        ])
                        high_precision_tangent_prop = self._find_property_smart(build_settings, [
                            'use_high_precision_tangent_basis',
                            'bUseHighPrecisionTangentBasis'
                        ])
                        recompute_tangent_prop = self._find_property_smart(build_settings, [
                            'recompute_tangents',
                            'bRecomputeTangents'
                        ])
                        recompute_normal_prop = self._find_property_smart(build_settings, [
                            'recompute_normals',
                            'bRecomputeNormals'
                        ])

                        if not full_precision_uv_prop:
                            msg = f"⚠️ {mesh_name} 找不到全UV精度属性，尝试通用检测..."
                            self.append_log(msg)
                            full_precision_uv_prop = self._find_property_fallback(build_settings, ['full', 'precision', 'uv'])

                        if not high_precision_tangent_prop:
                            high_precision_tangent_prop = self._find_property_fallback(build_settings, ['high', 'precision', 'tangent'])

                        if not recompute_tangent_prop:
                            msg = f"⚠️ {mesh_name} 找不到重算法线切线属性，尝试通用检测..."
                            self.append_log(msg)
                            recompute_tangent_prop = self._find_property_fallback(build_settings, ['recompute', 'tangent'])

                        if not recompute_normal_prop:
                            recompute_normal_prop = self._find_property_fallback(build_settings, ['recompute', 'normal'])

                        self.append_log(
                            f"  检测属性: full_uv={full_precision_uv_prop}, high_tangent={high_precision_tangent_prop}, "
                            f"recompute_tangent={recompute_tangent_prop}, recompute_normal={recompute_normal_prop}"
                        )

                        if not full_precision_uv_prop:
                            msg = f"❌ {mesh_name} 关键属性检测失败"
                            self.append_log(msg)
                            available_props = [p for p in dir(build_settings) if not p.startswith('_')]
                            self.append_log(f"  可用属性: {available_props[:15]}")
                            failed_count += 1
                            continue

                        # 处理所有 LOD
                        modified = False
                        for lod_index in range(lod_count):
                            try:
                                lod_settings = self._get_lod_build_settings(mesh, lod_index)
                                lod_modified = False

                                if enabled_options["full_precision_uv"]:
                                    if not self._get_property_value(lod_settings, full_precision_uv_prop, False):
                                        if self._set_property_value(lod_settings, full_precision_uv_prop, True):
                                            lod_modified = True
                                        else:
                                            self.append_log(f"    LOD{lod_index} 设置全UV精度失败")

                                if enabled_options["sync_build_flags"]:
                                    if high_precision_tangent_prop and not self._get_property_value(lod_settings, high_precision_tangent_prop, False):
                                        if self._set_property_value(lod_settings, high_precision_tangent_prop, True):
                                            lod_modified = True

                                    if recompute_tangent_prop and not self._get_property_value(lod_settings, recompute_tangent_prop, False):
                                        if self._set_property_value(lod_settings, recompute_tangent_prop, True):
                                            lod_modified = True

                                    if recompute_normal_prop and not self._get_property_value(lod_settings, recompute_normal_prop, False):
                                        if self._set_property_value(lod_settings, recompute_normal_prop, True):
                                            lod_modified = True

                                if lod_modified:
                                    self._set_lod_build_settings(mesh, lod_index, lod_settings)
                                    modified = True

                                verify_pairs = []
                                if enabled_options["full_precision_uv"]:
                                    verify_pairs.append((full_precision_uv_prop, True))
                                if enabled_options["sync_build_flags"] and high_precision_tangent_prop:
                                    verify_pairs.append((high_precision_tangent_prop, True))

                                verified, detail = self._verify_settings(
                                    mesh,
                                    lod_index,
                                    verify_pairs,
                                )
                                if not verified:
                                    self.append_log(f"    ⚠️ LOD{lod_index} 读回校验失败: {detail}")
                                else:
                                    self.append_log(f"    LOD{lod_index} 设置已写入")
                                    
                            except Exception as e:
                                msg = f"⚠️ {mesh_name} LOD{lod_index} 处理异常: {str(e)}"
                                self.append_log(msg)
                                unreal.log_warning(msg)
                                continue

                        if modified:
                            self._apply_mesh_changes(mesh, mesh_path)
                            success_count += 1
                            self.append_log(f"✅ 成功: {mesh_name} (LOD{lod_count}个)")
                        else:
                            self.append_log(f"⏭️ {mesh_name} 已是最优设置，跳过")
                            skip_count += 1

                    except Exception as e:
                        msg = f"❌ {mesh_name} 处理失败: {str(e)}"
                        self.append_log(msg)
                        unreal.log_error(msg)
                        failed_count += 1
                        continue

            # 显示最终结果
            self.append_log("=" * 60)
            result_msg = f"✨ 操作完成！成功: {success_count}, 跳过: {skip_count}, 失败: {failed_count}, 总计: {len(static_meshes)}"
            self.append_log(result_msg)
            self.set_status(result_msg)
            unreal.log(result_msg)

        except Exception as e:
            error_msg = f"💥 异常错误: {str(e)}"
            self.append_log(error_msg)
            self.set_status(error_msg)
            unreal.log_error(error_msg)

    def _find_property_smart(self, obj, preferred_names):
        """精确查找属性：按优先级尝试指定的属性名"""
        for prop_name in preferred_names:
            if hasattr(obj, prop_name):
                return prop_name
        return None

    def _find_property_fallback(self, obj, patterns):
        """模糊查找属性：根据关键词模式搜索"""
        for prop in dir(obj):
            if prop.startswith('_'):
                continue
            lower_prop = prop.lower()
            if any(p.lower() in lower_prop for p in patterns):
                return prop
        return None

    def _find_property(self, obj, patterns):
        """备用方法：兼容旧代码"""
        return self._find_property_fallback(obj, patterns)
